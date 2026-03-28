from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import threading
import time
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

try:
    import MetaTrader5 as mt5  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - runtime optional dependency
    mt5 = None

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, ConfigDict

try:
    import MetaTrader5 as mt5  # type: ignore
except ImportError:  # pragma: no cover
    mt5 = None

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = BASE_DIR / "data"
STATE_FILE = DATA_DIR / "dashboard_state.json"

STATIC_DIR.mkdir(exist_ok=True)
TEMPLATES_DIR.mkdir(exist_ok=True)
DATA_DIR.mkdir(exist_ok=True)


ORDER_EXECUTION_ENABLED = os.getenv("ATLAS_ENABLE_MT5_ORDERS", "false").lower() in {"1", "true", "yes", "on"}
MT5_AUTO_SYNC_SECONDS = float(os.getenv("ATLAS_MT5_SYNC_SECONDS", "2.5"))
MT5_HISTORY_LOOKBACK_DAYS = max(1, int(os.getenv("ATLAS_MT5_HISTORY_DAYS", "30")))
DEFAULT_ORDER_DEVIATION = int(os.getenv("ATLAS_MT5_DEFAULT_DEVIATION", "20"))
MAX_ORDER_DEVIATION = int(os.getenv("ATLAS_MT5_MAX_DEVIATION", "50"))
TRAILING_BE_TRIGGER_R = float(os.getenv("ATLAS_TRAILING_BE_TRIGGER_R", "1.0"))
TRAILING_ATR_PERIOD = int(os.getenv("ATLAS_TRAILING_ATR_PERIOD", "14"))
TRAILING_ATR_MULTIPLIER = float(os.getenv("ATLAS_TRAILING_ATR_MULTIPLIER", "1.5"))
TRAILING_MIN_STEP_POINTS = float(os.getenv("ATLAS_TRAILING_MIN_STEP_POINTS", "25"))
TRAILING_MIN_UPDATE_SECONDS = float(os.getenv("ATLAS_TRAILING_MIN_UPDATE_SECONDS", "15"))
TRAILING_CYCLE_SECONDS = float(os.getenv("ATLAS_TRAILING_CYCLE_SECONDS", "5"))
TRAILING_TIMEFRAME = os.getenv("ATLAS_TRAILING_TIMEFRAME", "M5").upper()
try:
    LOCAL_TZ = ZoneInfo(os.getenv("ATLAS_LOCAL_TZ", "Asia/Jakarta"))
except Exception:  # pragma: no cover - fallback for runtimes without tzdata
    LOCAL_TZ = datetime.now().astimezone().tzinfo
AUTO_TRADE_MIN_CONFIDENCE = float(os.getenv("ATLAS_AUTO_TRADE_MIN_CONFIDENCE", "0.60"))
AUTO_TRADE_COOLDOWN_SECONDS = float(os.getenv("ATLAS_AUTO_TRADE_COOLDOWN_SECONDS", "120"))
AUTO_TRADE_ALLOWED = os.getenv("ATLAS_ENABLE_AUTO_TRADING", "true").lower() in {"1", "true", "yes", "on"}
RUNTIME_LOOP_SECONDS = max(1.0, float(os.getenv("ATLAS_RUNTIME_LOOP_SECONDS", "2.0")))


def now_local() -> datetime:
    return datetime.now().astimezone()


def now_wib() -> str:
    return now_local().strftime("%H:%M WIB")


def iso_now() -> str:
    return now_local().isoformat(timespec="seconds")


def parse_guard_datetime(value: Any) -> datetime | None:
    if value in {None, "", "Unknown"}:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=LOCAL_TZ)
    return dt


def common_mt5_paths() -> list[str]:
    appdata = Path.home() / "AppData" / "Roaming" / "MetaQuotes" / "Terminal"
    candidates = [
        Path("C:/Program Files/MetaTrader 5/terminal64.exe"),
        Path("C:/Program Files/MetaTrader 5/terminal.exe"),
        Path("C:/Program Files (x86)/MetaTrader 5/terminal64.exe"),
        Path("C:/Program Files (x86)/MetaTrader 5/terminal.exe"),
        Path("C:/Program Files/MetaQuotes/Terminal/terminal64.exe"),
        Path("C:/Program Files (x86)/MetaQuotes/Terminal/terminal64.exe"),
        Path.home() / "AppData" / "Local" / "Programs" / "MetaTrader 5" / "terminal64.exe",
    ]
    if appdata.exists():
        for terminal_dir in appdata.iterdir():
            terminal_exe = terminal_dir / "terminal64.exe"
            if terminal_exe.exists():
                candidates.append(terminal_exe)
    seen: set[str] = set()
    ordered: list[str] = []
    for path in candidates:
        normalized = str(path)
        if normalized not in seen:
            ordered.append(normalized)
            seen.add(normalized)
    return ordered


def as_float(value: Any) -> float | None:
    try:
        if value in {None, "", "Unknown"}:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def clamp_int(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, int(value)))


def normalize_symbol(symbol: str) -> str:
    return (symbol or "").strip().upper()


def approx_on_step(value: float, step: float, minimum: float) -> bool:
    if step <= 0:
        return True
    ratio = (value - minimum) / step
    return math.isclose(ratio, round(ratio), abs_tol=1e-9)


def round_to_digits(value: float | None, digits: int) -> float | None:
    if value is None:
        return None
    return round(float(value), max(digits, 0))


def safe_float(value: Any, fallback: float) -> float:
    parsed = as_float(value)
    return fallback if parsed is None else float(parsed)


def snap_volume_to_step(volume: float, *, minimum: float, step: float, maximum: float | None = None) -> float:
    normalized = max(float(volume), float(minimum or 0.0))
    if step and step > 0:
        steps = round((normalized - (minimum or 0.0)) / step)
        normalized = (minimum or 0.0) + (steps * step)
    if maximum and maximum > 0:
        normalized = min(normalized, maximum)
    return round(max(normalized, float(minimum or 0.0)), 8)


def build_volume_guidance(*, state: dict[str, Any], strategy: dict[str, Any] | None = None, signal: dict[str, Any] | None = None, requested_volume: float | None = None) -> dict[str, Any]:
    mt5_state = state.get("mt5", {})
    profile = mt5_state.get("symbol_profile", {})
    volume_min = safe_float(profile.get("volume_min"), 0.01)
    volume_step = safe_float(profile.get("volume_step"), 0.01)
    volume_max = safe_float(profile.get("volume_max"), 100.0)
    confidence = safe_float((signal or {}).get("confidence"), 0.0)
    guard_issues = [str(item) for item in ((signal or {}).get("guard_issues") or []) if item]
    spread_points = safe_float(mt5_state.get("tick", {}).get("spread_points"), 0.0)
    spread_guard = safe_float((state.get("risk_profile") or {}).get("spread_guard_pts"), 25.0)
    environment = str(state.get("environment") or "UNKNOWN").upper()
    allow_scalping = bool((state.get("risk_profile") or {}).get("allow_scalping", True))
    has_open_positions = bool(state.get("positions")) or int(state.get("open_positions") or 0) > 0
    strategy_style = "SCALPING" if (strategy or {}).get("is_scalping") else "INTRADAY"

    recommended = snap_volume_to_step(volume_min, minimum=volume_min, step=volume_step, maximum=volume_max)
    if requested_volume is not None:
        requested_normalized = snap_volume_to_step(float(requested_volume), minimum=volume_min, step=volume_step, maximum=volume_max)
    else:
        requested_normalized = recommended

    reasons = [
        f"Mode sekarang tetap supervised {environment}.",
        f"Broker lot rule: min {volume_min:.2f}, step {volume_step:.2f}" + (f", max {volume_max:.2f}." if volume_max > 0 else "."),
    ]
    if signal is not None:
        reasons.append(f"Signal confidence terbaca sekitar {confidence * 100:.0f}%.")
    if spread_points > 0 and spread_guard > 0:
        reasons.append(f"Spread live {spread_points:.0f} pts vs guard {spread_guard:.0f} pts.")
    if guard_issues:
        reasons.append("Ada guard issue aktif, jadi saran tetap lot minimum sampai setup lebih bersih.")
    elif confidence >= 0.7:
        reasons.append("Setup terlihat cukup rapi, tapi sistem ini belum punya data balance/equity untuk sizing berbasis risiko uang.")
    else:
        reasons.append("Kualitas setup belum cukup untuk membenarkan sizing agresif.")
    if has_open_positions:
        reasons.append("Masih ada posisi terbuka, jadi tambah size tidak disarankan.")
    if strategy_style == "SCALPING" and not allow_scalping:
        reasons.append("Risk profile saat ini mematikan scalping live.")

    return {
        "recommended_volume": recommended,
        "requested_volume": requested_normalized,
        "default_volume": recommended,
        "broker_limits": {
            "min": round(volume_min, 8),
            "step": round(volume_step, 8),
            "max": round(volume_max, 8),
        },
        "recommended_label": "Recommended default",
        "requested_label": "Selected volume",
        "basis": [
            "signal structure (entry/SL/TP, confidence, guard issues)",
            "broker lot constraints (min/max/step)",
            "demo-only supervised execution safeguards",
            "current spread/open-position restrictions",
        ],
        "explanation": "Saran default Atlas adalah lot minimum broker yang valid. Sistem belum punya account balance, %risk, atau nilai per-point yang cukup untuk risk sizing yang serius, jadi volume recommendation sengaja konservatif dan demo-safe.",
        "reason_lines": reasons,
    }


def parse_mt5_epoch(value: Any) -> str | None:
    raw = as_float(value)
    if raw is None or raw <= 0:
        return None
    try:
        return datetime.fromtimestamp(float(raw), tz=now_local().tzinfo).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def summarize_plan_source(signal: dict[str, Any] | None, *, used_signal_levels: bool) -> dict[str, str]:
    if signal and used_signal_levels:
        return {
            "label": "Signal-derived plan",
            "detail": "Entry/SL/TP diambil dari evaluator signal live, lalu hanya dicek ulang ke guard broker.",
            "kind": "signal",
        }
    return {
        "label": "Fallback heuristic / guardrail estimate",
        "detail": "Entry/SL/TP dibentuk dari tick live + baseline stop/RR karena signal level tidak lengkap atau tidak dipakai. Ini estimasi operasional, bukan claim setup baru dari evaluator.",
        "kind": "fallback",
    }


def build_broker_history_view(snapshot: dict[str, Any], symbol: str) -> dict[str, Any]:
    deals = snapshot.get("history_deals") or []
    orders = snapshot.get("history_orders") or []
    symbol_upper = str(symbol or "").upper()
    relevant_orders = [item for item in orders if str(item.get("symbol") or "").upper() == symbol_upper]
    out: list[dict[str, Any]] = []
    position_map: dict[str, dict[str, Any]] = {}
    for deal in deals:
        if str(deal.get("symbol") or "").upper() != symbol_upper:
            continue
        entry_code = int(deal.get("entry") or 0)
        if entry_code == 0:
            position_map[str(deal.get("position_id") or deal.get("order") or deal.get("ticket") or len(position_map))] = deal
            continue
        if entry_code not in {1, 2}:
            continue
        key = str(deal.get("position_id") or deal.get("order") or deal.get("ticket") or len(out))
        opener = position_map.get(key)
        profit = as_float(deal.get("profit")) or 0.0
        commission = as_float(deal.get("commission")) or 0.0
        swap = as_float(deal.get("swap")) or 0.0
        net = profit + commission + swap
        if net > 0.0000001:
            result = "WIN"
        elif net < -0.0000001:
            result = "LOSS"
        else:
            result = "BE"
        side = "BUY" if int((opener or deal).get("type") or 0) == 0 else "SELL"
        out.append({
            "source": "broker_mt5",
            "position_id": key,
            "deal_ticket": str(deal.get("ticket") or ""),
            "order_ticket": str(deal.get("order") or ""),
            "symbol": deal.get("symbol") or symbol,
            "strategy": (deal.get("comment") or (opener or {}).get("comment") or "MT5 broker history").strip() or "MT5 broker history",
            "side": side,
            "entry": stringify((opener or {}).get("price")),
            "exit": stringify(deal.get("price")),
            "lot": stringify(deal.get("volume"), 2),
            "gross_profit": format_money(profit),
            "commission": format_money(commission),
            "swap": format_money(swap),
            "pnl": format_money(net),
            "result": result,
            "reason": deal.get("comment") or deal.get("reason") or "Broker closed deal",
            "opened_at": parse_mt5_epoch((opener or {}).get("time")),
            "closed_at": parse_mt5_epoch(deal.get("time")),
            "audit": {
                "entry_deal_ticket": str((opener or {}).get("ticket") or ""),
                "exit_deal_ticket": str(deal.get("ticket") or ""),
                "exit_order_ticket": str(deal.get("order") or ""),
                "entry_comment": (opener or {}).get("comment"),
                "exit_comment": deal.get("comment"),
                "entry_reason": (opener or {}).get("reason"),
                "exit_reason": deal.get("reason"),
            },
        })
    out.sort(key=lambda item: item.get("closed_at") or "", reverse=True)
    return {
        "available": True,
        "lookback_days": snapshot.get("history_window_days", MT5_HISTORY_LOOKBACK_DAYS),
        "closed_trades": out,
        "closed_trade_count": len(out),
        "history_order_count": len(relevant_orders),
        "source_truth": "MT5 history_deals/history_orders",
        "audit_fields": ["position_id", "entry_deal_ticket", "exit_deal_ticket", "exit_order_ticket", "gross_profit", "commission", "swap", "net_pnl"],
        "message": (f"Broker history tersinkron {len(out)} closed deal(s) untuk {symbol_upper} dalam {snapshot.get('history_window_days', MT5_HISTORY_LOOKBACK_DAYS)} hari terakhir." if out else f"Handshake MT5 aktif, tapi belum ada closed deal {symbol_upper} yang kebaca dalam {snapshot.get('history_window_days', MT5_HISTORY_LOOKBACK_DAYS)} hari terakhir."),
    }


def parse_rr_value(text: Any, fallback: float = 2.0) -> float:
    if not text:
        return fallback
    raw = str(text).replace('?', '-').replace('?', '-').replace('R', '').strip()
    nums: list[float] = []
    for chunk in raw.split('-'):
        try:
            nums.append(float(chunk.strip()))
        except ValueError:
            continue
    if not nums:
        return fallback
    return sum(nums) / len(nums)


def parse_money(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    cleaned = text.replace(',', '')
    match = re.search(r'-?\$?\s*(-?\d+(?:\.\d+)?)', cleaned.replace('+', ''))
    if not match:
        return None
    amount = float(match.group(1))
    if text.startswith('-') or '-$' in text:
        amount = -abs(amount)
    elif text.startswith('+') or '+$' in text:
        amount = abs(amount)
    return amount


def format_money(value: float, digits: int = 2) -> str:
    sign = '+' if value > 0 else ''
    return f"{sign}${value:.{digits}f}"


def format_ratio(value: float | None, digits: int = 2, suffix: str = '') -> str:
    if value is None or not math.isfinite(value):
        return '—'
    return f"{value:.{digits}f}{suffix}"


def format_percent(value: float | None, digits: int = 1) -> str:
    if value is None or not math.isfinite(value):
        return '—'
    return f"{value:.{digits}f}%"


def format_price(value: float | None, digits: int) -> str:
    if value is None:
        return "None"
    return f"{float(value):.{max(digits, 0)}f}"


def forward_stop_improvement(side: str, candidate: float | None, current_sl: float | None, point: float, min_step_points: float) -> bool:
    if candidate is None:
        return False
    threshold = max(point * max(min_step_points, 0.0), point / 2 if point > 0 else 0.0)
    if current_sl is None:
        return True
    if side == "BUY":
        return candidate > current_sl + threshold
    return candidate < current_sl - threshold


def materially_different(a: float | None, b: float | None, point: float, min_step_points: float) -> bool:
    if a is None or b is None:
        return a != b
    threshold = max(point * max(min_step_points, 0.0), point / 2 if point > 0 else 0.0)
    return abs(a - b) > threshold


def trailing_status_label(status: str, reason: str | None = None, rr: float | None = None, candidate: float | None = None, digits: int = 2) -> str:
    base = {
        "inactive": "Inactive",
        "armed": "Armed",
        "preview": "Preview",
        "moved": "Moved",
        "cooldown": "Cooldown",
        "failed": "Failed",
        "manual": "Manual",
        "scheduled": "Scheduled",
    }.get(status, status.title())
    parts = [base]
    if rr is not None:
        parts.append(f"{rr:.2f}R")
    if candidate is not None and status in {"preview", "moved", "cooldown", "failed", "manual"}:
        parts.append(f"SL {format_price(candidate, digits)}")
    if reason:
        parts.append(reason)
    return " ? ".join(parts)


def trailing_timeframe_constant(name: str) -> int | None:
    return mt5_constant(f"TIMEFRAME_{name}")


def coerce_float(value: Any, field_name: str) -> float | None:
    if value in {None, ""}:
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"{field_name} must be a number.") from exc


def coerce_int(value: Any, field_name: str) -> int | None:
    if value in {None, ""}:
        return None
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"{field_name} must be an integer.") from exc


def parse_action_value(raw_value: str | None) -> dict[str, Any]:
    raw = (raw_value or "").strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=422, detail="Action payload JSON is invalid.") from exc
        if not isinstance(parsed, dict):
            raise HTTPException(status_code=422, detail="Action payload JSON must be an object.")
        return parsed
    return {"value": raw}


def mt5_constant(name: str, default: int | None = None) -> int | None:
    return getattr(mt5, name, default) if mt5 is not None else default


def describe_trade_retcode(retcode: int | None) -> str:
    mapping = {
        mt5_constant("TRADE_RETCODE_DONE"): "Broker execution done.",
        mt5_constant("TRADE_RETCODE_DONE_PARTIAL"): "Broker execution partially filled.",
        mt5_constant("TRADE_RETCODE_PLACED"): "Broker accepted the request.",
        mt5_constant("TRADE_RETCODE_REQUOTE"): "Broker requoted the order.",
        mt5_constant("TRADE_RETCODE_REJECT"): "Broker rejected the request.",
        mt5_constant("TRADE_RETCODE_CANCEL"): "Broker cancelled the request.",
        mt5_constant("TRADE_RETCODE_INVALID"): "Broker marked the request invalid.",
        mt5_constant("TRADE_RETCODE_INVALID_VOLUME"): "Broker rejected the volume.",
        mt5_constant("TRADE_RETCODE_INVALID_PRICE"): "Broker rejected the price.",
        mt5_constant("TRADE_RETCODE_INVALID_STOPS"): "Broker rejected SL/TP stops.",
        mt5_constant("TRADE_RETCODE_TRADE_DISABLED"): "Trading disabled on broker/terminal side.",
        mt5_constant("TRADE_RETCODE_MARKET_CLOSED"): "Market is closed.",
        mt5_constant("TRADE_RETCODE_NO_MONEY"): "Not enough margin.",
        mt5_constant("TRADE_RETCODE_PRICE_CHANGED"): "Price changed before fill.",
        mt5_constant("TRADE_RETCODE_PRICE_OFF"): "No broker price available.",
        mt5_constant("TRADE_RETCODE_TOO_MANY_REQUESTS"): "Too many requests sent to broker.",
        mt5_constant("TRADE_RETCODE_NO_CHANGES"): "Broker reports no changes were needed.",
        mt5_constant("TRADE_RETCODE_SERVER_DISABLES_AT"): "Broker server disabled autotrading.",
        mt5_constant("TRADE_RETCODE_CLIENT_DISABLES_AT"): "Client terminal disabled autotrading.",
        mt5_constant("TRADE_RETCODE_LOCKED"): "Broker locked the trade context.",
        mt5_constant("TRADE_RETCODE_FROZEN"): "Order/position is frozen by broker.",
    }
    return mapping.get(retcode, "Broker returned an unclassified retcode.")


def describe_result(result: Any) -> dict[str, Any]:
    if result is None:
        code, message = mt5.last_error() if mt5 is not None else (None, "MT5 module unavailable")
        return {"ok": False, "retcode": None, "retcode_label": "NONE", "message": f"MT5 returned None [{code}] {message}"}
    payload = result._asdict()
    request = payload.get("request")
    if request is not None:
        payload["request"] = request._asdict()
    retcode = payload.get("retcode")
    message = payload.get("comment") or describe_trade_retcode(retcode)
    done_codes = {mt5_constant("TRADE_RETCODE_DONE"), mt5_constant("TRADE_RETCODE_PLACED"), mt5_constant("TRADE_RETCODE_DONE_PARTIAL"), mt5_constant("TRADE_RETCODE_NO_CHANGES")}
    return {
        "ok": retcode in done_codes,
        "retcode": retcode,
        "retcode_label": describe_trade_retcode(retcode),
        "message": message,
        "raw": payload,
    }


def broker_check_request(request: dict[str, Any]) -> dict[str, Any]:
    checked = mt5.order_check(request)
    if checked is None:
        code, message = mt5.last_error()
        raise HTTPException(status_code=409, detail=f"Broker order_check unavailable [{code}] {message}")
    payload = checked._asdict()
    if payload.get("request") is not None:
        payload["request"] = payload["request"]._asdict()
    retcode = payload.get("retcode")
    if retcode not in {mt5_constant("TRADE_RETCODE_DONE"), 0}:
        raise HTTPException(
            status_code=422,
            detail={
                "message": f"Broker order_check blocked request: {describe_trade_retcode(retcode)}",
                "broker_check": payload,
            },
        )
    return payload


def stringify(value: Any, digits: int = 2) -> str:
    if value is None:
        return "Unknown"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def normalize_trade_mode(value: Any) -> str:
    trade_modes = {
        0: "DISABLED",
        1: "LONG_ONLY",
        2: "SHORT_ONLY",
        3: "CLOSE_ONLY",
        4: "FULL_ACCESS",
    }
    return trade_modes.get(value, str(value))


def infer_account_environment(*, login: Any = None, server: Any = None, company: Any = None) -> str:
    haystack = " ".join(str(item or "") for item in (login, server, company)).lower()
    if not haystack.strip():
        return "UNKNOWN"
    if any(token in haystack for token in ("demo", "practice", "trial", "test")):
        return "DEMO"
    if any(token in haystack for token in ("real", "live", "ecn", "pro", "raw")):
        return "REAL"
    return "UNKNOWN"


def trading_session_context(*, when: datetime | None = None, session_filter: list[str] | None = None) -> dict[str, Any]:
    current = when.astimezone(timezone.utc) if when else now_local().astimezone(timezone.utc)
    hour = current.hour + (current.minute / 60.0)
    active_sessions: list[str] = []
    if 0 <= hour < 8:
        active_sessions.append("Asia")
    if 7 <= hour < 16:
        active_sessions.append("London")
    if 12 <= hour < 21:
        active_sessions.append("New York")
    if not active_sessions:
        active_sessions.append("Off-hours")

    configured = [str(item or "").strip() for item in (session_filter or []) if str(item or "").strip()]
    configured_norm = {item.casefold(): item for item in configured}
    allowed = True
    blocked_by: list[str] = []
    if configured:
        allowed = any(session.casefold() in configured_norm for session in active_sessions)
        if not allowed:
            blocked_by = configured
    label = " + ".join(active_sessions)
    return {
        "label": label,
        "utc_hour": round(hour, 2),
        "active_sessions": active_sessions,
        "configured_sessions": configured,
        "allowed": allowed,
        "blocked_by": blocked_by,
        "timestamp_utc": current.isoformat(timespec="seconds"),
    }


def latest_rows_session_context(rows: list[dict[str, Any]] | None, session_filter: list[str] | None = None) -> dict[str, Any]:
    if rows:
        last_time = as_float(rows[-1].get("time"))
        if last_time and last_time >= 946684800:
            try:
                return trading_session_context(when=datetime.fromtimestamp(last_time, tz=timezone.utc), session_filter=session_filter)
            except (OSError, OverflowError, ValueError):
                pass
    return trading_session_context(session_filter=session_filter)


class MT5Bridge:
    def __init__(self) -> None:
        self.last_snapshot: dict[str, Any] | None = None
        self.last_snapshot_at: datetime | None = None

    def _module_ready(self) -> bool:
        return mt5 is not None

    def _prepare_path(self, configured_path: str | None, detected_paths: list[str] | None = None) -> str:
        configured = (configured_path or "").strip()
        if configured and Path(configured).exists():
            return configured
        for path in detected_paths or []:
            if Path(path).exists():
                return path
        return ""

    def _connect(self, terminal_path: str | None) -> tuple[bool, str | None, str]:
        if not self._module_ready():
            return False, "MetaTrader5 Python package not installed on runtime host.", "unavailable"
        kwargs: dict[str, Any] = {}
        mode = "implicit"
        if terminal_path:
            kwargs["path"] = terminal_path
            mode = "explicit_path"
        ok = mt5.initialize(**kwargs)
        if not ok and terminal_path:
            code, message = mt5.last_error()
            ok = mt5.initialize()
            if ok:
                return True, None, "implicit_fallback"
            return False, f"initialize failed [{code}] {message}", mode
        if not ok:
            code, message = mt5.last_error()
            return False, f"initialize failed [{code}] {message}", mode
        return True, None, mode

    def snapshot(self, configured_path: str | None, detected_paths: list[str] | None = None, symbol: str = "XAUUSD", force: bool = False) -> dict[str, Any]:
        if (
            not force
            and self.last_snapshot is not None
            and self.last_snapshot_at is not None
            and (now_local() - self.last_snapshot_at).total_seconds() < MT5_AUTO_SYNC_SECONDS
        ):
            return deepcopy(self.last_snapshot)

        terminal_path = self._prepare_path(configured_path, detected_paths)
        base = {
            "connected": False,
            "module_available": self._module_ready(),
            "terminal_path": terminal_path,
            "path_used": terminal_path or None,
            "initialize_mode": "not_attempted",
            "handshake_verified": False,
            "smoke_test": {"package": self._module_ready(), "initialize": False, "account": False, "symbol": False, "tick": False},
            "version": None,
            "error": None,
            "account": None,
            "terminal_info": None,
            "symbol": None,
            "tick": None,
            "positions": [],
            "orders": [],
            "history_orders": [],
            "history_deals": [],
            "history_window_days": MT5_HISTORY_LOOKBACK_DAYS,
            "order_execution_enabled": ORDER_EXECUTION_ENABLED,
            "can_trade": False,
            "timestamp": iso_now(),
        }
        if not base["module_available"]:
            base["error"] = "MetaTrader5 Python package not installed on runtime host."
        else:
            ok, error, mode = self._connect(terminal_path or None)
            base["initialize_mode"] = mode
            if not ok:
                base["error"] = error
            else:
                try:
                    base["smoke_test"]["initialize"] = True
                    terminal_info = mt5.terminal_info()
                    account_info = mt5.account_info()
                    symbol_info = mt5.symbol_info(symbol)
                    if symbol_info and not symbol_info.visible:
                        mt5.symbol_select(symbol, True)
                        symbol_info = mt5.symbol_info(symbol)
                    tick = mt5.symbol_info_tick(symbol)
                    positions = mt5.positions_get(symbol=symbol) or []
                    orders = mt5.orders_get(symbol=symbol) or []
                    history_from = now_local() - timedelta(days=MT5_HISTORY_LOOKBACK_DAYS)
                    history_to = now_local() + timedelta(minutes=1)
                    history_orders = mt5.history_orders_get(history_from, history_to) or []
                    history_deals = mt5.history_deals_get(history_from, history_to) or []
                    base["version"] = mt5.version()
                    base["terminal_info"] = terminal_info._asdict() if terminal_info else None
                    base["account"] = account_info._asdict() if account_info else None
                    base["symbol"] = symbol_info._asdict() if symbol_info else None
                    base["tick"] = tick._asdict() if tick else None
                    base["positions"] = [item._asdict() for item in positions]
                    base["orders"] = [item._asdict() for item in orders]
                    base["history_orders"] = [item._asdict() for item in history_orders]
                    base["history_deals"] = [item._asdict() for item in history_deals]
                    base["smoke_test"]["account"] = account_info is not None
                    base["smoke_test"]["symbol"] = symbol_info is not None
                    base["smoke_test"]["tick"] = tick is not None
                    base["handshake_verified"] = all(base["smoke_test"].values())
                    base["connected"] = base["handshake_verified"]
                    base["can_trade"] = bool(account_info and account_info.trade_allowed and account_info.trade_expert)
                    if terminal_info is not None:
                        base["path_used"] = terminal_info._asdict().get("path") or base["path_used"]
                    if not base["handshake_verified"] and base["error"] is None:
                        failed = [name for name, ok in base["smoke_test"].items() if not ok]
                        base["error"] = f"Smoke test incomplete: {', '.join(failed)}"
                finally:
                    mt5.shutdown()

        self.last_snapshot = deepcopy(base)
        self.last_snapshot_at = now_local()
        return deepcopy(base)

    def _ensure_execution_allowed(self, action_label: str) -> None:
        if not ORDER_EXECUTION_ENABLED:
            raise HTTPException(status_code=409, detail=f"MT5 {action_label} disabled. Set ATLAS_ENABLE_MT5_ORDERS=true after demo verification.")

    def _open_live_session(self, *, configured_path: str | None, detected_paths: list[str] | None, symbol: str) -> tuple[dict[str, Any], str]:
        snapshot = self.snapshot(configured_path, detected_paths, symbol=symbol, force=True)
        if not snapshot["connected"]:
            raise HTTPException(status_code=409, detail=f"MT5 not connected: {snapshot['error']}")
        if not snapshot["can_trade"]:
            raise HTTPException(status_code=409, detail="Connected account is not trade-enabled for expert execution.")
        terminal_path = snapshot["terminal_path"]
        ok, error, _ = self._connect(terminal_path)
        if not ok:
            raise HTTPException(status_code=409, detail=f"Unable to re-open MT5 session: {error}")
        return snapshot, terminal_path

    def validate_order_request(self, *, configured_path: str | None, detected_paths: list[str] | None, symbol: str, side: str, volume: float, sl: float | None = None, tp: float | None = None, price: float | None = None, comment: str = "Atlas dashboard", deviation: int | None = None) -> dict[str, Any]:
        requested_symbol = normalize_symbol(symbol)
        requested_side = side.upper()
        snapshot = self.snapshot(configured_path, detected_paths, symbol=requested_symbol, force=True)
        if not snapshot["connected"]:
            raise HTTPException(status_code=409, detail=f"MT5 handshake belum verified: {snapshot['error']}")
        symbol_info = snapshot.get("symbol") or {}
        tick = snapshot.get("tick") or {}
        account = snapshot.get("account") or {}
        issues: list[str] = []
        warnings: list[str] = []

        broker_symbol = normalize_symbol(symbol_info.get("name") or requested_symbol)
        if requested_symbol != "XAUUSD":
            issues.append("Guard aktif: endpoint ini hanya mengizinkan symbol XAUUSD untuk demo test.")
        if not symbol_info:
            issues.append(f"Symbol {requested_symbol} tidak tersedia di terminal MT5.")
        elif broker_symbol != requested_symbol:
            issues.append(f"Requested symbol {requested_symbol} tidak match dengan broker symbol {broker_symbol}.")

        ask = as_float(tick.get("ask"))
        bid = as_float(tick.get("bid"))
        point = as_float(symbol_info.get("point")) or 0.01
        digits = int(symbol_info.get("digits") or 2)
        entry_price = float(price) if price is not None else (ask if requested_side == "BUY" else bid)
        if entry_price is None or entry_price <= 0:
            issues.append("Harga entry tidak tersedia dari tick MT5.")
            entry_price = 0.0

        volume_min = as_float(symbol_info.get("volume_min")) or 0.0
        volume_step = as_float(symbol_info.get("volume_step")) or 0.0
        volume_max = as_float(symbol_info.get("volume_max")) or 0.0
        if volume_min and volume < volume_min:
            issues.append(f"Volume {volume} di bawah minimum broker {volume_min}.")
        if volume_max and volume > volume_max:
            issues.append(f"Volume {volume} di atas maksimum broker {volume_max}.")
        if volume_step and not approx_on_step(volume, volume_step, volume_min or 0.0):
            issues.append(f"Volume {volume} tidak sesuai lot step broker {volume_step}.")

        spread_points = ((ask - bid) / point) if ask is not None and bid is not None and point > 0 else None
        spread_limit = float(os.getenv("ATLAS_MT5_MAX_SPREAD_POINTS", str(snapshot.get("risk_profile_spread_guard") or 25)))
        if spread_points is not None and spread_points > spread_limit:
            issues.append(f"Spread {spread_points:.2f} pts melewati limit {spread_limit:.2f} pts.")

        stop_level = as_float(symbol_info.get("trade_stops_level")) or 0.0
        freeze_level = as_float(symbol_info.get("trade_freeze_level")) or 0.0
        min_stop_distance = max(stop_level, freeze_level)
        if sl is not None:
            sl_distance = abs(entry_price - sl) / point if point > 0 else None
            if requested_side == "BUY" and sl >= entry_price:
                issues.append("BUY order butuh SL di bawah harga entry.")
            if requested_side == "SELL" and sl <= entry_price:
                issues.append("SELL order butuh SL di atas harga entry.")
            if sl_distance is not None and min_stop_distance and sl_distance < min_stop_distance:
                issues.append(f"SL distance {sl_distance:.2f} pts di bawah minimum stop/freeze {min_stop_distance:.2f} pts.")
        else:
            warnings.append("SL belum diisi. Demo test sebaiknya tetap pakai SL.")
        if tp is not None:
            tp_distance = abs(tp - entry_price) / point if point > 0 else None
            if requested_side == "BUY" and tp <= entry_price:
                issues.append("BUY order butuh TP di atas harga entry.")
            if requested_side == "SELL" and tp >= entry_price:
                issues.append("SELL order butuh TP di bawah harga entry.")
            if tp_distance is not None and min_stop_distance and tp_distance < min_stop_distance:
                issues.append(f"TP distance {tp_distance:.2f} pts di bawah minimum stop/freeze {min_stop_distance:.2f} pts.")

        requested_deviation = clamp_int(deviation if deviation is not None else DEFAULT_ORDER_DEVIATION, 0, MAX_ORDER_DEVIATION)
        trade_mode = normalize_trade_mode(symbol_info.get("trade_mode"))
        execution_ready = snapshot["connected"] and snapshot["can_trade"] and not issues
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": requested_symbol,
            "volume": round(volume, 8),
            "type": mt5.ORDER_TYPE_BUY if requested_side == "BUY" else mt5.ORDER_TYPE_SELL,
            "price": round(entry_price, digits),
            "deviation": requested_deviation,
            "magic": 20260327,
            "comment": (comment or "Atlas dashboard")[:31],
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        if sl is not None:
            request["sl"] = round(sl, digits)
        if tp is not None:
            request["tp"] = round(tp, digits)

        broker_check = None
        if execution_ready:
            ok, error, _ = self._connect(snapshot["terminal_path"])
            if ok:
                try:
                    checked = mt5.order_check(request)
                    if checked is not None:
                        broker_check = checked._asdict()
                        if broker_check.get("request") is not None:
                            broker_check["request"] = broker_check["request"]._asdict()
                        rc = broker_check.get("retcode")
                        if rc not in {mt5_constant("TRADE_RETCODE_DONE"), 0}:
                            issues.append(f"Broker order_check blocked request: {describe_trade_retcode(rc)}")
                    else:
                        code, message = mt5.last_error()
                        warnings.append(f"Broker order_check unavailable [{code}] {message}")
                finally:
                    mt5.shutdown()
            else:
                warnings.append(f"Broker order_check skipped: {error}")

        sl_distance_pts = abs(entry_price - sl) / point if sl is not None and point > 0 else None
        tp_distance_pts = abs(tp - entry_price) / point if tp is not None and point > 0 else None
        rr = (tp_distance_pts / sl_distance_pts) if sl_distance_pts and tp_distance_pts else None
        execution_state = "enabled" if ORDER_EXECUTION_ENABLED and not issues else ("guarded" if not ORDER_EXECUTION_ENABLED and not issues else "blocked")
        return {
            "ok": not issues,
            "status": execution_state,
            "execution_enabled": ORDER_EXECUTION_ENABLED,
            "requested_symbol": requested_symbol,
            "broker_symbol": broker_symbol,
            "side": requested_side,
            "volume": volume,
            "price": round(entry_price, digits),
            "sl": sl,
            "tp": tp,
            "sl_distance_pts": round(sl_distance_pts, 2) if sl_distance_pts is not None else None,
            "tp_distance_pts": round(tp_distance_pts, 2) if tp_distance_pts is not None else None,
            "rr_estimate": round(rr, 2) if rr is not None else None,
            "spread_points": round(spread_points, 2) if spread_points is not None else None,
            "spread_limit_points": spread_limit,
            "stop_level_points": stop_level,
            "freeze_level_points": freeze_level,
            "min_stop_distance_points": min_stop_distance,
            "volume_min": volume_min,
            "volume_max": volume_max,
            "volume_step": volume_step,
            "deviation": requested_deviation,
            "trade_mode": trade_mode,
            "can_trade": snapshot["can_trade"],
            "account_login": account.get("login"),
            "account_server": account.get("server"),
            "issues": issues,
            "warnings": warnings,
            "guard_message": "Execution tetap diblok default sampai ATLAS_ENABLE_MT5_ORDERS=true.",
            "broker_check": broker_check,
            "request": request,
        }

    def send_order(self, *, configured_path: str | None, detected_paths: list[str] | None, symbol: str, side: str, volume: float, sl: float | None = None, tp: float | None = None, comment: str = "Atlas dashboard", price: float | None = None, deviation: int | None = None) -> dict[str, Any]:
        preview = self.validate_order_request(configured_path=configured_path, detected_paths=detected_paths, symbol=symbol, side=side, volume=volume, sl=sl, tp=tp, price=price, comment=comment, deviation=deviation)
        if not preview["ok"]:
            raise HTTPException(status_code=422, detail={"message": "Order preview blocked by safeguards.", "preview": preview})
        self._ensure_execution_allowed("order execution")
        self._open_live_session(configured_path=configured_path, detected_paths=detected_paths, symbol=preview["requested_symbol"])
        try:
            result = mt5.order_send(preview["request"])
            outcome = describe_result(result)
            if not outcome["ok"]:
                raise HTTPException(status_code=409, detail={"message": outcome["message"], "broker": outcome, "preview": preview})
            return {"preview": preview, "broker": outcome}
        finally:
            mt5.shutdown()
            self.last_snapshot = None

    def close_position(self, *, configured_path: str | None, detected_paths: list[str] | None, ticket: int, symbol: str, volume: float | None = None, deviation: int | None = None, comment: str = "Atlas close", partial_only: bool = False) -> dict[str, Any]:
        self._ensure_execution_allowed("position close")
        self._open_live_session(configured_path=configured_path, detected_paths=detected_paths, symbol=symbol)
        try:
            positions = mt5.positions_get(ticket=ticket) or []
            if not positions:
                raise HTTPException(status_code=404, detail=f"Position ticket {ticket} not found in MT5.")
            position = positions[0]
            requested_symbol = normalize_symbol(symbol)
            if requested_symbol and normalize_symbol(position.symbol) != requested_symbol:
                raise HTTPException(status_code=409, detail=f"Ticket {ticket} belongs to {position.symbol}, not {requested_symbol}.")
            tick = mt5.symbol_info_tick(position.symbol)
            symbol_info = mt5.symbol_info(position.symbol)
            if not tick or not symbol_info:
                raise HTTPException(status_code=404, detail=f"Tick/symbol unavailable for {position.symbol}.")
            close_volume = float(volume if volume is not None else position.volume)
            current_volume = float(position.volume)
            volume_step = as_float(getattr(symbol_info, 'volume_step', None)) or 0.0
            volume_min = as_float(getattr(symbol_info, 'volume_min', None)) or 0.0
            volume_max = as_float(getattr(symbol_info, 'volume_max', None)) or 0.0
            digits = int(getattr(symbol_info, 'digits', 2) or 2)
            if close_volume <= 0 or close_volume > current_volume:
                raise HTTPException(status_code=422, detail=f"Close volume must be > 0 and <= current position volume {position.volume}.")
            if volume_max and close_volume > volume_max:
                raise HTTPException(status_code=422, detail=f"Close volume {close_volume} exceeds broker max lot {volume_max}.")
            if volume_step and not approx_on_step(close_volume, volume_step, volume_min or 0.0):
                raise HTTPException(status_code=422, detail=f"Close volume {close_volume} does not match broker lot step {volume_step}.")
            if partial_only and math.isclose(close_volume, current_volume, abs_tol=1e-9):
                raise HTTPException(status_code=422, detail="Partial close volume must be smaller than current position volume. Use Close Now to exit fully.")
            remaining_volume = round(current_volume - close_volume, 8)
            is_partial = remaining_volume > 0
            if is_partial:
                if volume_min and remaining_volume < volume_min:
                    raise HTTPException(status_code=422, detail=f"Remaining volume {remaining_volume:.2f} would be below broker minimum {volume_min}.")
                if volume_step and not approx_on_step(remaining_volume, volume_step, volume_min or 0.0):
                    raise HTTPException(status_code=422, detail=f"Remaining volume {remaining_volume:.2f} would violate broker lot step {volume_step}.")
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": position.symbol,
                "volume": round(close_volume, 8),
                "position": position.ticket,
                "type": mt5.ORDER_TYPE_SELL if position.type == mt5.POSITION_TYPE_BUY else mt5.ORDER_TYPE_BUY,
                "price": round_to_digits(tick.bid if position.type == mt5.POSITION_TYPE_BUY else tick.ask, digits),
                "deviation": clamp_int(deviation if deviation is not None else DEFAULT_ORDER_DEVIATION, 0, MAX_ORDER_DEVIATION),
                "magic": 20260327,
                "comment": comment[:31],
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC,
            }
            broker_check = broker_check_request(request)
            result = mt5.order_send(request)
            outcome = describe_result(result)
            if not outcome["ok"]:
                raise HTTPException(status_code=409, detail={"message": outcome["message"], "broker": outcome, "broker_check": broker_check, "request": request})
            return {
                "request": request,
                "broker_check": broker_check,
                "broker": outcome,
                "partial": is_partial,
                "closed_volume": round(close_volume, 8),
                "remaining_volume": remaining_volume,
            }
        finally:
            mt5.shutdown()
            self.last_snapshot = None

    def move_position_sltp(self, *, configured_path: str | None, detected_paths: list[str] | None, ticket: int, symbol: str, sl: float | None = None, tp: float | None = None) -> dict[str, Any]:
        self._ensure_execution_allowed("SL/TP modification")
        self._open_live_session(configured_path=configured_path, detected_paths=detected_paths, symbol=symbol)
        try:
            positions = mt5.positions_get(ticket=ticket) or []
            if not positions:
                raise HTTPException(status_code=404, detail=f"Position ticket {ticket} not found in MT5.")
            position = positions[0]
            requested_symbol = normalize_symbol(symbol)
            if requested_symbol and normalize_symbol(position.symbol) != requested_symbol:
                raise HTTPException(status_code=409, detail=f"Ticket {ticket} belongs to {position.symbol}, not {requested_symbol}.")
            symbol_info = mt5.symbol_info(position.symbol)
            tick = mt5.symbol_info_tick(position.symbol)
            if not symbol_info or not tick:
                raise HTTPException(status_code=404, detail=f"Tick/symbol unavailable for {position.symbol}.")
            entry_reference = tick.bid if position.type == mt5.POSITION_TYPE_BUY else tick.ask
            point = as_float(getattr(symbol_info, 'point', None)) or 0.01
            digits = int(getattr(symbol_info, 'digits', 2) or 2)
            stop_level = as_float(getattr(symbol_info, 'trade_stops_level', None)) or 0.0
            freeze_level = as_float(getattr(symbol_info, 'trade_freeze_level', None)) or 0.0
            min_stop_distance = max(stop_level, freeze_level)
            if sl is None and tp is None:
                raise HTTPException(status_code=422, detail="Provide SL and/or TP for modification.")
            if sl is not None:
                if position.type == mt5.POSITION_TYPE_BUY and sl >= entry_reference:
                    raise HTTPException(status_code=422, detail="For BUY positions, SL must stay below current bid.")
                if position.type == mt5.POSITION_TYPE_SELL and sl <= entry_reference:
                    raise HTTPException(status_code=422, detail="For SELL positions, SL must stay above current ask.")
                dist = abs(entry_reference - sl) / point if point > 0 else 0
                if min_stop_distance and dist < min_stop_distance:
                    raise HTTPException(status_code=422, detail=f"SL distance {dist:.2f} pts is below broker stop/freeze minimum {min_stop_distance:.2f} pts.")
            if tp is not None:
                if position.type == mt5.POSITION_TYPE_BUY and tp <= entry_reference:
                    raise HTTPException(status_code=422, detail="For BUY positions, TP must stay above current bid.")
                if position.type == mt5.POSITION_TYPE_SELL and tp >= entry_reference:
                    raise HTTPException(status_code=422, detail="For SELL positions, TP must stay below current ask.")
                dist = abs(tp - entry_reference) / point if point > 0 else 0
                if min_stop_distance and dist < min_stop_distance:
                    raise HTTPException(status_code=422, detail=f"TP distance {dist:.2f} pts is below broker stop/freeze minimum {min_stop_distance:.2f} pts.")
            next_sl = round_to_digits(position.sl if sl is None else sl, digits)
            next_tp = round_to_digits(position.tp if tp is None else tp, digits)
            current_sl = round_to_digits(as_float(position.sl), digits)
            current_tp = round_to_digits(as_float(position.tp), digits)
            if next_sl == current_sl and next_tp == current_tp:
                raise HTTPException(status_code=422, detail="No effective SL/TP change detected.")
            request = {
                "action": mt5.TRADE_ACTION_SLTP,
                "symbol": position.symbol,
                "position": position.ticket,
                "sl": next_sl or 0.0,
                "tp": next_tp or 0.0,
                "magic": 20260327,
                "comment": "Atlas move SLTP",
            }
            broker_check = broker_check_request(request)
            result = mt5.order_send(request)
            outcome = describe_result(result)
            if not outcome["ok"]:
                raise HTTPException(status_code=409, detail={"message": outcome["message"], "broker": outcome, "broker_check": broker_check, "request": request})
            return {
                "request": request,
                "broker_check": broker_check,
                "broker": outcome,
                "before": {"sl": current_sl, "tp": current_tp},
                "after": {"sl": next_sl, "tp": next_tp},
            }
        finally:
            mt5.shutdown()
            self.last_snapshot = None



DEFAULT_STATE: dict[str, Any] = {
    "bot_status": "PAUSED",
    "bot_mode": "MANUAL_SAFE",
    "auto_trading": {
        "enabled": False,
        "session_authorized": False,
        "authorized_environment": None,
        "demo_only": False,
        "require_mt5_orders_enabled": True,
        "allowed": AUTO_TRADE_ALLOWED,
        "status": "disabled",
        "last_decision": "Auto-trading idle.",
        "last_signal_id": None,
        "last_attempt_at": None,
        "last_execution_at": None,
        "cooldown_seconds": AUTO_TRADE_COOLDOWN_SECONDS,
        "min_confidence": AUTO_TRADE_MIN_CONFIDENCE,
        "default_volume": 0.01,
    },
    "operator_controls": {
        "volume_lot": 0.01,
        "selected_environment": "DEMO",
        "strategy_mode": "stack",
        "strategy_code": "BREAKOUT_RETEST_ADX",
        "selected_strategy_codes": ["BREAKOUT_RETEST_ADX", "VWAP_PULLBACK_TREND"],
        "indicator_mode": "strategy_default",
        "single_indicator": "Market Structure",
        "execution_policy": {
            "max_total_open_positions": 2,
            "max_positions_per_strategy": 1,
            "max_positions_per_symbol": 2,
            "opposite_signal_policy": "block",
            "same_direction_stacking": False,
            "cooldown_seconds": 120,
        },
        "note": "",
        "effective_strategy_codes": [],
        "effective_indicator_names": [],
        "execution_blocked": False,
        "execution_block_reason": "",
        "summary": "",
    },
    "runtime_daemon": {
        "enabled": True,
        "status": "idle",
        "loop_seconds": RUNTIME_LOOP_SECONDS,
        "started_at": None,
        "stopped_at": None,
        "last_tick_at": None,
        "last_success_at": None,
        "next_tick_due": None,
        "last_error": None,
        "tick_count": 0,
        "thread_name": None,
        "source": "startup-loop",
    },
    "bot_ready": False,
    "bot_readiness_score": 40,
    "readiness_label": "Menunggu handshake MT5 real.",
    "mt5_status": "DISCOVERY_PENDING",
    "environment": "DEMO",
    "symbol": "XAUUSD",
    "timeframe_focus": ["M1", "M5", "M15"],
    "risk_profile": {
        "risk_per_trade_pct": 0.35,
        "max_daily_loss_pct": 1.5,
        "max_open_positions": 1,
        "allow_scalping": True,
        "news_guard": True,
        "market_regime_guard": True,
        "regime_min_trend_score": 0.58,
        "session_filter": ["London", "New York"],
        "spread_guard_pts": 25,
        "news_blackout_minutes_before": 20,
        "news_blackout_minutes_after": 20,
        "news_manual_block_until": None,
        "news_events": [],
    },
    "mt5": {
        "module_status": "UNVERIFIED",
        "auto_detect_enabled": True,
        "terminal_path": "",
        "detected_paths": [],
        "selected_path_source": "none",
        "last_discovery": None,
        "python_package_hint": "MetaTrader5 Python package needed on runtime host for real bridge.",
        "package_available": False,
        "package_name": "MetaTrader5",
        "initialize_mode": "not_attempted",
        "last_error": None,
        "connection": {
            "connected": False,
            "initialized": False,
            "authorized": False,
            "terminal_connected": False,
            "trade_allowed": False,
            "expert_enabled": False,
            "dlls_allowed": False,
        },
        "login_state_hint": "Tidak pakai mock koneksi. Status diambil dari handshake runtime MT5.",
        "account": {
            "login": "Unknown",
            "server": "Unknown",
            "environment_hint": "UNKNOWN",
            "balance": None,
            "equity": None,
            "margin_free": None,
            "profit": None,
            "currency": None,
            "company": None,
            "name": None,
            "leverage": None,
            "name": "Unknown",
            "currency": "Unknown",
        },
        "symbol_profile": {
            "requested_symbol": "XAUUSD",
            "symbol_found": False,
            "digits": "Unknown",
            "point": "Unknown",
            "trade_mode": "Unknown",
            "contract_size": None,
            "spread_float": None,
            "visible": False,
            "ask": None,
            "bid": None,
            "spread_points": None,
            "tick_time": None,
            "spread_points": "Unknown",
            "description": "Unknown",
        },
        "tick": {
            "bid": "Unknown",
            "ask": "Unknown",
            "spread_points": "Unknown",
            "time": None,
        },
        "terminal": {
            "connected": False,
            "version": "Unknown",
            "company": "Unknown",
            "name": "Unknown",
            "trade_allowed": False,
            "tradeapi_disabled": False,
        },
        "positions_synced": 0,
        "orders_synced": 0,
        "history": {
            "available": False,
            "lookback_days": MT5_HISTORY_LOOKBACK_DAYS,
            "closed_trades": [],
            "closed_trade_count": 0,
            "history_order_count": 0,
            "message": "Broker history belum tersedia karena handshake MT5 belum verified.",
        },
        "path_ready": False,
        "handshake_verified": False,
        "order_execution_enabled": ORDER_EXECUTION_ENABLED,
        "order_execution_guard": "Enable ATLAS_ENABLE_MT5_ORDERS=true only after verification. REAL mode still requires explicit REAL selection + Start Bot session authorization.",
        "bridge_message": "Belum ada koneksi MT5 yang diverifikasi dari backend lokal.",
        "last_error": None,
        "last_runtime_sync": None,
        "trailing": {
            "enabled": True,
            "mode": "BE_ATR",
            "timeframe": TRAILING_TIMEFRAME,
            "be_trigger_r": TRAILING_BE_TRIGGER_R,
            "atr_period": TRAILING_ATR_PERIOD,
            "atr_multiplier": TRAILING_ATR_MULTIPLIER,
            "min_step_points": TRAILING_MIN_STEP_POINTS,
            "min_update_seconds": TRAILING_MIN_UPDATE_SECONDS,
            "cycle_seconds": TRAILING_CYCLE_SECONDS,
            "active": False,
            "status": "idle",
            "last_cycle": None,
            "last_action": "Belum ada trailing cycle.",
            "tickets": {},
        },
    },
    "execution_checklist": [
        {"label": "FastAPI dashboard & state persistence", "done": True},
        {"label": "Strategy / indicator config editor", "done": True},
        {"label": "Trade journal, filters, CSV export", "done": True},
        {"label": "Risk guardrails & readiness summary", "done": True},
        {"label": "MT5 terminal path discovered", "done": False},
        {"label": "MT5 Python bridge handshake verified", "done": False},
        {"label": "Real demo order path enabled + verified", "done": False},
    ],
    "open_positions": 0,
    "daily_pnl": "$0.00",
    "drawdown": "0.0%",
    "spread": "Unknown",
    "active_strategies": 3,
    "news_block": "ON around red news",
    "last_sync": now_wib(),
    "last_sync_iso": iso_now(),
    "toast_message": "Improved XAUUSD stack loaded.",
    "default_setup_focus": "Prioritaskan continuation dan breakout retest. Scalping hanya saat spread sehat + struktur jelas.",
    "execution_model": "Structure first, strength second, timing last.",
    "setup_recommendations": [
        {
            "title": "Primary intraday",
            "strategy_code": "BREAKOUT_RETEST_ADX",
            "label": "Non-scalping",
            "detail": "Pakai saat range pecah dengan candle close bersih, retest valid, dan ADX naik > 20.",
        },
        {
            "title": "Trend continuation",
            "strategy_code": "VWAP_PULLBACK_TREND",
            "label": "Non-scalping",
            "detail": "Dipakai saat bias session jelas di atas/bawah VWAP dan pullback tetap menghormati structure.",
        },
        {
            "title": "Fast execution only",
            "strategy_code": "LIQUIDITY_SWEEP_SCALP",
            "label": "Scalping",
            "detail": "Hanya untuk NY/London volatility burst saat ada sweep level lalu reclaim cepat. Hindari saat chop.",
        },
    ],
    "strategies": [
        {
            "code": "BREAKOUT_RETEST_ADX",
            "name": "Breakout Retest + ADX Expansion",
            "description": "Setup utama XAUUSD untuk pecah level penting lalu entry di retest ketika strength ikut expand.",
            "enabled": True,
            "priority": 1,
            "timeframe": "M5 / M15",
            "status": "ACTIVE",
            "market": "Breakout / Expansion",
            "style": "INTRADAY",
            "is_scalping": False,
            "profile_label": "Primary",
            "entry_model": "Breakout candle close > level, tunggu retest rapi, entry saat rejection/continuation candle muncul.",
            "default_setup": "Level H1/M15 + S/R Auto + ADX rising + ATR expansion",
            "mandatory_indicators": ["Market Structure", "S/R Auto", "ADX", "ATR"],
            "optional_indicators": ["VWAP", "Session High/Low", "Sniper"],
            "winrate": "57–62%",
            "rr": "2R–4R",
            "risk_note": "Skip jika breakout cuma wick dan spread melebar di atas guard.",
            "entry_checklist": ["Level HTF clear", "Breakout close valid", "Retest respected", "ADX > 20"],
        },
        {
            "code": "VWAP_PULLBACK_TREND",
            "name": "VWAP Pullback Trend Continuation",
            "description": "Mengikuti bias intraday saat harga pullback ke VWAP / EMA zone tapi structure trend belum rusak.",
            "enabled": True,
            "priority": 2,
            "timeframe": "M5 / M15",
            "status": "ACTIVE",
            "market": "Trend Continuation",
            "style": "INTRADAY",
            "is_scalping": False,
            "profile_label": "Core",
            "entry_model": "Ambil continuation setelah pullback dangkal ke VWAP/EMA dan BOS kecil searah bias session.",
            "default_setup": "VWAP session + EMA 20/50 + structure HH/HL atau LL/LH + ADX healthy",
            "mandatory_indicators": ["VWAP", "Market Structure", "EMA", "ADX"],
            "optional_indicators": ["ATR", "S/R Auto", "Sniper"],
            "winrate": "54–59%",
            "rr": "2R–3.5R",
            "risk_note": "Jangan chase candle extended jauh dari VWAP.",
            "entry_checklist": ["Bias session aligned", "Pullback shallow", "VWAP respected", "Continuation trigger present"],
        },
        {
            "code": "LIQUIDITY_SWEEP_SCALP",
            "name": "Liquidity Sweep Reversal Scalp",
            "description": "Scalping cepat setelah sweep liquidity intraday lalu reclaim level dengan displacement yang jelas.",
            "enabled": True,
            "priority": 3,
            "timeframe": "M1 / M5",
            "status": "ACTIVE",
            "market": "Reversal / Liquidity",
            "style": "SCALPING",
            "is_scalping": True,
            "profile_label": "Fast",
            "entry_model": "Cari stop hunt di high/low session, tunggu reclaim + shift structure kecil, lalu eksekusi cepat.",
            "default_setup": "Session high/low + market structure shift + VWAP reclaim + ATR cukup",
            "mandatory_indicators": ["Market Structure", "Session High/Low", "VWAP"],
            "optional_indicators": ["ATR", "S/R Auto", "ADX"],
            "winrate": "51–57%",
            "rr": "1.4R–2.2R",
            "risk_note": "Only valid when spread is healthy and liquidity burst is real, not random chop.",
            "entry_checklist": ["Liquidity sweep confirmed", "Reclaim candle closes back inside", "Micro structure shift", "Spread <= guard"],
        },
        {
            "code": "RANGE_FADE_VWAP",
            "name": "Range Fade to VWAP",
            "description": "Countertrend ringan untuk market yang benar-benar range, fade edge range menuju mean intraday.",
            "enabled": False,
            "priority": 4,
            "timeframe": "M1 / M5",
            "status": "DISABLED",
            "market": "Range / Mean Reversion",
            "style": "SCALPING",
            "is_scalping": True,
            "profile_label": "Secondary",
            "entry_model": "Hanya aktif saat ADX lemah dan range terbaca jelas; fade edge ke arah VWAP/mean.",
            "default_setup": "ADX below trend threshold + clear box range + rejection wick at edge",
            "mandatory_indicators": ["VWAP", "S/R Auto", "ADX"],
            "optional_indicators": ["Market Structure", "ATR", "Sniper"],
            "winrate": "48–55%",
            "rr": "1.2R–1.8R",
            "risk_note": "Disable by default; not worth it in messy gold sessions.",
            "entry_checklist": ["ADX weak", "Range clear", "Edge rejection", "No red news nearby"],
        },
    ],
    "indicators": [
        {
            "code": "MARKET_STRUCTURE",
            "name": "Market Structure",
            "enabled": True,
            "role": "Framework",
            "classification": "Mandatory core",
            "function": "Membaca BOS, CHoCH, HH/HL, dan LL/LH untuk menentukan apakah setup valid atau cuma noise.",
            "params": "Swing map M15/M5 with execution trigger M1/M5",
            "used_by": ["BREAKOUT_RETEST_ADX", "VWAP_PULLBACK_TREND", "LIQUIDITY_SWEEP_SCALP", "RANGE_FADE_VWAP"],
        },
        {
            "code": "SR_AUTO",
            "name": "S/R Auto",
            "enabled": True,
            "role": "Key Levels",
            "classification": "Mandatory core",
            "function": "Menandai support/resistance utama untuk breakout, retest, dan fade zone secara lebih konsisten.",
            "params": "Auto HTF zones + reaction clustering",
            "used_by": ["BREAKOUT_RETEST_ADX", "VWAP_PULLBACK_TREND", "RANGE_FADE_VWAP", "LIQUIDITY_SWEEP_SCALP"],
        },
        {
            "code": "ADX",
            "name": "ADX",
            "enabled": True,
            "role": "Trend Strength",
            "classification": "Mandatory / filter",
            "function": "Filter kekuatan trend. Dipakai untuk membedakan expansion sehat vs chop / range lemah.",
            "params": "14 · monitor >20 for expansion context",
            "used_by": ["BREAKOUT_RETEST_ADX", "VWAP_PULLBACK_TREND", "RANGE_FADE_VWAP", "LIQUIDITY_SWEEP_SCALP"],
        },
        {
            "code": "VWAP",
            "name": "VWAP",
            "enabled": True,
            "role": "Session Bias",
            "classification": "Mandatory for session bias",
            "function": "Memberi fair value intraday, bias session, dan area pullback / reclaim yang relevan untuk gold.",
            "params": "Session VWAP",
            "used_by": ["VWAP_PULLBACK_TREND", "LIQUIDITY_SWEEP_SCALP", "RANGE_FADE_VWAP", "BREAKOUT_RETEST_ADX"],
        },
        {
            "code": "ATR",
            "name": "ATR",
            "enabled": True,
            "role": "Volatility",
            "classification": "Execution support",
            "function": "Mengukur volatilitas untuk buffer breakout, SL rasional, dan validasi apakah candle punya tenaga.",
            "params": "14",
            "used_by": ["BREAKOUT_RETEST_ADX", "LIQUIDITY_SWEEP_SCALP", "RANGE_FADE_VWAP", "VWAP_PULLBACK_TREND"],
        },
        {
            "code": "EMA",
            "name": "EMA",
            "enabled": True,
            "role": "Trend Map",
            "classification": "Optional / continuation aid",
            "function": "Membantu membaca slope trend dan pullback zone, tapi tidak menggantikan pembacaan structure.",
            "params": "20 / 50",
            "used_by": ["VWAP_PULLBACK_TREND"],
        },
        {
            "code": "SESSION_HL",
            "name": "Session High/Low",
            "enabled": True,
            "role": "Liquidity",
            "classification": "Scalp trigger",
            "function": "Menandai high/low sesi Asia, London, atau NY untuk sweep, fake break, dan liquidity reversal.",
            "params": "Asia / London / NY session extremes",
            "used_by": ["LIQUIDITY_SWEEP_SCALP", "BREAKOUT_RETEST_ADX"],
        },
        {
            "code": "SNIPER",
            "name": "Sniper Trigger",
            "enabled": False,
            "role": "Timing",
            "classification": "Optional confirmation",
            "function": "Konfirmasi timing entry saja. Boleh dipakai kalau membantu, tapi bukan syarat valid setup.",
            "params": "Confirmation mode only",
            "used_by": ["BREAKOUT_RETEST_ADX", "VWAP_PULLBACK_TREND", "RANGE_FADE_VWAP"],
        },
    ],
    "positions": [],
    "trades": [
        {"strategy": "BREAKOUT_RETEST_ADX", "side": "BUY", "entry": 3021.20, "exit": 3026.90, "pnl": "+$28.50", "result": "WIN", "reason": "retest_follow_through"},
        {"strategy": "VWAP_PULLBACK_TREND", "side": "SELL", "entry": 3030.00, "exit": 3031.10, "pnl": "-$11.00", "result": "LOSS", "reason": "pullback_failed"},
        {"strategy": "LIQUIDITY_SWEEP_SCALP", "side": "BUY", "entry": 3018.10, "exit": 3018.90, "pnl": "+$4.50", "result": "BE", "reason": "partial_then_be"},
        {"strategy": "BREAKOUT_RETEST_ADX", "side": "BUY", "entry": 3009.60, "exit": 3015.40, "pnl": "+$29.00", "result": "WIN", "reason": "adx_expansion"},
        {"strategy": "LIQUIDITY_SWEEP_SCALP", "side": "SELL", "entry": 3042.80, "exit": 3041.50, "pnl": "+$13.00", "result": "WIN", "reason": "session_sweep_reversal"}
    ],
    "performance": {
        "total_trades": 5,
        "closed_trades": 5,
        "win_rate": "60.0%",
        "loss_rate": "20.0%",
        "break_even_rate": "20.0%",
        "avg_rr": "—",
        "profit_factor": "5.40",
        "expectancy_r": "—",
        "expectancy_pnl": "+$11.80",
        "total_pnl": "+$59.00",
        "avg_pnl": "+$11.80",
        "max_drawdown": "$11.00",
        "execution_count": 0,
        "signal_closed_count": 0,
        "signal_conversion_rate": "—",
        "data_freshness": "local-state",
        "data_notes": [
            "Win/loss/PnL metrics diturunkan dari trade journal lokal.",
            "R-based metrics hanya muncul jika risk-per-trade / stop history tersedia.",
        ],
    },
    "journal_tags": {},
    "filters": {"trade_result": "ALL", "trade_strategy": "ALL"},
    "signal_engine": {
        "enabled": True,
        "status": "idle",
        "cadence_seconds": 45,
        "last_scan": None,
        "last_scan_started_at": None,
        "last_scan_trigger": None,
        "force_scan": False,
        "latest_signal_id": None,
        "active_signal_ids": [],
        "queue": [],
        "latest_by_strategy": {},
        "latest_by_strategy_ids": {},
        "confirmations": {},
        "registry": {},
        "history": [],
        "history_limit": 160,
        "pending_approvals": [],
        "last_error": None,
        "summary": "Signal engine belum scan live MT5 candles.",
    },
    "activity_log": [
        {"time": now_wib(), "message": "Improved XAUUSD system initialized."},
    ],
}


class TogglePayload(BaseModel):
    enabled: bool


class StrategyUpdate(BaseModel):
    name: str
    description: str
    timeframe: str
    market: str
    priority: int
    rr: str


class IndicatorUpdate(BaseModel):
    name: str
    role: str
    function: str
    params: str


class ActionPayload(BaseModel):
    action: str
    entity_type: str | None = None
    entity_id: str | None = None
    value: str | None = None


class TradeFilterUpdate(BaseModel):
    result: str
    strategy: str


class MT5ConfigUpdate(BaseModel):
    terminal_path: str = ""
    login: str = ""
    server: str = ""
    notes: str = ""


class ManualNewsEvent(BaseModel):
    model_config = ConfigDict(extra='allow')

    title: str = Field(min_length=1, max_length=120)
    starts_at: str = Field(min_length=10, max_length=40)
    impact: str = Field(default='high', pattern='^(?i)(high|medium|low|red)$')
    currency: str = Field(default='USD', min_length=1, max_length=12)
    enabled: bool = True
    note: str = ''


class RiskProfileUpdate(BaseModel):
    risk_per_trade_pct: float = Field(ge=0.01, le=5)
    max_daily_loss_pct: float = Field(ge=0.1, le=20)
    max_open_positions: int = Field(ge=1, le=10)
    spread_guard_pts: int = Field(ge=1, le=200)
    allow_scalping: bool
    news_guard: bool
    market_regime_guard: bool = True
    regime_min_trend_score: float = Field(default=0.58, ge=0.3, le=0.9)
    news_blackout_minutes_before: int = Field(default=20, ge=0, le=240)
    news_blackout_minutes_after: int = Field(default=20, ge=0, le=240)
    news_manual_block_until: str | None = None
    news_events: list[ManualNewsEvent] = Field(default_factory=list)


class OperatorConfigUpdate(BaseModel):
    volume_lot: float = Field(ge=0.01, le=100)
    selected_environment: str = Field(default="DEMO", pattern='^(?i)(DEMO|REAL)$')
    strategy_mode: str = Field(pattern='^(stack|single|multi_stack)$')
    strategy_code: str
    selected_strategy_codes: list[str] = Field(default_factory=list)
    indicator_mode: str = Field(pattern='^(strategy_default|single_indicator_review)$')
    single_indicator: str
    max_total_open_positions: int = Field(default=2, ge=1, le=10)
    max_positions_per_strategy: int = Field(default=1, ge=1, le=10)
    max_positions_per_symbol: int = Field(default=2, ge=1, le=10)
    opposite_signal_policy: str = Field(default='block', pattern='^(block|allow)$')
    same_direction_stacking: bool = False
    cooldown_seconds: int = Field(default=120, ge=0, le=3600)
    note: str = ''


class OrderPreviewPayload(BaseModel):
    symbol: str = "XAUUSD"
    side: str = Field(pattern="^(BUY|SELL)$")
    volume: float = Field(gt=0, le=100)
    sl: float | None = None
    tp: float | None = None
    price: float | None = None
    comment: str = "Atlas dashboard"
    deviation: int | None = Field(default=None, ge=0, le=MAX_ORDER_DEVIATION)


class PositionUpdatePayload(BaseModel):
    ticket: int
    sl: float | None = None
    tp: float | None = None


class PartialClosePayload(BaseModel):
    ticket: int
    volume: float = Field(gt=0, le=100)
    deviation: int | None = Field(default=None, ge=0, le=MAX_ORDER_DEVIATION)
    comment: str = "Atlas partial close"


class SupervisedExecutionPayload(BaseModel):
    strategy_code: str
    side: str = Field(pattern="^(BUY|SELL)$")
    volume: float = Field(default=0.01, gt=0, le=100)
    mode: str = Field(default="preview", pattern="^(preview|execute)$")
    confirm: bool = False
    deviation: int | None = Field(default=None, ge=0, le=MAX_ORDER_DEVIATION)
    comment: str | None = None
    signal_id: str | None = None


class SignalConfirmPayload(BaseModel):
    volume: float = Field(default=0.01, gt=0, le=100)
    mode: str = Field(default="preview", pattern="^(preview|execute)$")
    confirm: bool = False
    deviation: int | None = Field(default=None, ge=0, le=MAX_ORDER_DEVIATION)
    comment: str | None = None


class SignalApprovalPayload(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    note: str | None = None


class SignalApprovalNotePayload(BaseModel):
    note: str | None = None


class StateStore:
    def __init__(self, path: Path):
        self.path = path
        self.bridge = MT5Bridge()
        self._lock = threading.RLock()
        self._runtime_stop = threading.Event()
        self._runtime_thread: threading.Thread | None = None
        self.state = self._load()

    def _load(self) -> dict[str, Any]:
        if self.path.exists():
            with self.path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            state = self._ensure_shape(data)
            self._save(state)
            return state
        data = deepcopy(DEFAULT_STATE)
        self._save(data)
        return data

    def _save(self, state: dict[str, Any] | None = None) -> None:
        payload = state or self.state
        with self.path.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)

    def _refresh_runtime_daemon_snapshot(self, state: dict[str, Any]) -> None:
        daemon_state = state.setdefault("runtime_daemon", {})
        daemon_state.setdefault("enabled", True)
        daemon_state["loop_seconds"] = float(daemon_state.get("loop_seconds") or RUNTIME_LOOP_SECONDS)
        daemon_state["thread_name"] = self._runtime_thread.name if self._runtime_thread else daemon_state.get("thread_name")
        if self._runtime_thread and self._runtime_thread.is_alive():
            daemon_state["status"] = "running"
        elif self._runtime_stop.is_set() and daemon_state.get("started_at"):
            daemon_state["status"] = "stopped"
        elif daemon_state.get("status") not in {"error", "running", "stopped"}:
            daemon_state["status"] = "idle"
        last_tick = daemon_state.get("last_tick_at")
        if last_tick:
            try:
                due_at = datetime.fromisoformat(last_tick).timestamp() + daemon_state["loop_seconds"]
                daemon_state["next_tick_due"] = datetime.fromtimestamp(due_at, tz=now_local().tzinfo).isoformat(timespec="seconds")
            except ValueError:
                daemon_state["next_tick_due"] = None
        else:
            daemon_state["next_tick_due"] = None

    def _ensure_shape(self, data: dict[str, Any]) -> dict[str, Any]:
        return self._deep_merge(deepcopy(DEFAULT_STATE), data)

    def _deep_merge(self, base: Any, override: Any) -> Any:
        if isinstance(base, dict) and isinstance(override, dict):
            merged = deepcopy(base)
            for key, value in override.items():
                merged[key] = self._deep_merge(base.get(key), value) if key in base else deepcopy(value)
            return merged
        return deepcopy(override)

    def get(self) -> dict[str, Any]:
        with self._lock:
            state = deepcopy(self.state)
            self.recalculate(state)
            self._refresh_runtime_daemon_snapshot(state)
            return state

    def commit(self) -> dict[str, Any]:
        with self._lock:
            self.recalculate(self.state)
            self._refresh_runtime_daemon_snapshot(self.state)
            self._save()
            return deepcopy(self.state)

    def runtime_tick(self) -> dict[str, Any]:
        with self._lock:
            daemon_state = self.state.setdefault("runtime_daemon", {})
            daemon_state["started_at"] = daemon_state.get("started_at") or iso_now()
            daemon_state["last_tick_at"] = iso_now()
            daemon_state["tick_count"] = int(daemon_state.get("tick_count") or 0) + 1
            daemon_state["status"] = "running"
            daemon_state["last_error"] = None
            try:
                self.recalculate(self.state)
                daemon_state["last_success_at"] = iso_now()
            except Exception as exc:
                daemon_state["status"] = "error"
                daemon_state["last_error"] = str(exc)
                self._refresh_runtime_daemon_snapshot(self.state)
                self._save()
                raise
            self._refresh_runtime_daemon_snapshot(self.state)
            self._save()
            return deepcopy(self.state)

    def start_runtime_daemon(self) -> None:
        with self._lock:
            daemon_state = self.state.setdefault("runtime_daemon", {})
            if self._runtime_thread and self._runtime_thread.is_alive():
                self._refresh_runtime_daemon_snapshot(self.state)
                return
            self._runtime_stop.clear()
            daemon_state.setdefault("started_at", iso_now())
            daemon_state["started_at"] = daemon_state.get("started_at") or iso_now()
            daemon_state["stopped_at"] = None
            daemon_state["status"] = "running"
            daemon_state["source"] = "startup-loop"
            thread = threading.Thread(target=self._runtime_loop, name="atlas-runtime-daemon", daemon=True)
            self._runtime_thread = thread
            daemon_state["thread_name"] = thread.name
            self._save()
            thread.start()

    def stop_runtime_daemon(self) -> None:
        thread = self._runtime_thread
        self._runtime_stop.set()
        if thread and thread.is_alive():
            thread.join(timeout=max(RUNTIME_LOOP_SECONDS * 2, 2.0))
        with self._lock:
            daemon_state = self.state.setdefault("runtime_daemon", {})
            daemon_state["status"] = "stopped"
            daemon_state["stopped_at"] = iso_now()
            self._refresh_runtime_daemon_snapshot(self.state)
            self._save()

    def _runtime_loop(self) -> None:
        while not self._runtime_stop.is_set():
            try:
                self.runtime_tick()
            except Exception:
                time.sleep(min(RUNTIME_LOOP_SECONDS, 5.0))
            if self._runtime_stop.wait(RUNTIME_LOOP_SECONDS):
                break

    def recalculate(self, state: dict[str, Any]) -> None:
        self._refresh_mt5_discovery(state)
        self._refresh_mt5_runtime(state)
        self._refresh_operator_controls(state)
        self._sync_signal_position_lifecycle(state)
        self._refresh_trailing_runtime(state)
        self._refresh_signal_engine(state)
        self._refresh_auto_trading(state)
        self._refresh_signal_volume_guidance(state)
        self._refresh_metrics(state)
        self._refresh_performance(state)
        self._refresh_strategies(state)
        self._refresh_indicators(state)
        self._refresh_trade_filters(state)
        self._refresh_runtime_summary(state)
        self._refresh_readiness(state)

    def _refresh_mt5_discovery(self, state: dict[str, Any]) -> None:
        mt5_state = state["mt5"]
        detected = [path for path in common_mt5_paths() if Path(path).exists()]
        mt5_state["detected_paths"] = detected
        mt5_state["last_discovery"] = iso_now()
        chosen_path = mt5_state.get("terminal_path", "").strip()
        if chosen_path and Path(chosen_path).exists():
            mt5_state["selected_path_source"] = "manual"
        elif detected:
            mt5_state["terminal_path"] = detected[0]
            mt5_state["selected_path_source"] = "auto-detected"
        else:
            mt5_state["selected_path_source"] = "none"
        current_path = mt5_state.get("terminal_path", "")
        mt5_state["path_ready"] = bool(current_path and Path(current_path).exists())
        mt5_state["symbol_profile"]["requested_symbol"] = state["symbol"]


    def _refresh_operator_controls(self, state: dict[str, Any]) -> None:
        controls = state.setdefault('operator_controls', {})
        strategies = state.get('strategies', [])
        indicators = state.get('indicators', [])
        strategy_codes = [str(item.get('code') or '').upper() for item in strategies]
        indicator_names = [str(item.get('name') or '') for item in indicators]
        controls['volume_lot'] = safe_float(controls.get('volume_lot'), 0.01)
        controls['strategy_mode'] = str(controls.get('strategy_mode') or 'stack').lower()
        if controls['strategy_mode'] not in {'stack', 'single', 'multi_stack'}:
            controls['strategy_mode'] = 'stack'
        selected_strategy = str(controls.get('strategy_code') or '').upper()
        if selected_strategy not in set(strategy_codes) and strategy_codes:
            selected_strategy = strategy_codes[0]
        controls['strategy_code'] = selected_strategy

        raw_selected = controls.get('selected_strategy_codes') or []
        if not isinstance(raw_selected, list):
            raw_selected = [raw_selected]
        selected_strategy_codes = []
        for code in raw_selected:
            normalized = str(code or '').upper()
            if normalized in strategy_codes and normalized not in selected_strategy_codes:
                selected_strategy_codes.append(normalized)
        if selected_strategy and selected_strategy not in selected_strategy_codes:
            selected_strategy_codes.insert(0, selected_strategy)
        if not selected_strategy_codes and strategy_codes:
            selected_strategy_codes = [strategy_codes[0]]
        controls['selected_strategy_codes'] = selected_strategy_codes

        controls['indicator_mode'] = str(controls.get('indicator_mode') or 'strategy_default').lower()
        if controls['indicator_mode'] not in {'strategy_default', 'single_indicator_review'}:
            controls['indicator_mode'] = 'strategy_default'
        selected_indicator = str(controls.get('single_indicator') or '').strip()
        if selected_indicator not in indicator_names and indicator_names:
            selected_indicator = indicator_names[0]
        controls['single_indicator'] = selected_indicator
        controls['note'] = str(controls.get('note') or '').strip()

        policy = controls.setdefault('execution_policy', {})
        policy['max_total_open_positions'] = max(1, int(policy.get('max_total_open_positions') or state.get('risk_profile', {}).get('max_open_positions', 1) or 1))
        policy['max_positions_per_strategy'] = max(1, int(policy.get('max_positions_per_strategy') or 1))
        policy['max_positions_per_symbol'] = max(1, int(policy.get('max_positions_per_symbol') or policy['max_total_open_positions']))
        policy['opposite_signal_policy'] = str(policy.get('opposite_signal_policy') or 'block').lower()
        if policy['opposite_signal_policy'] not in {'block', 'allow'}:
            policy['opposite_signal_policy'] = 'block'
        policy['same_direction_stacking'] = bool(policy.get('same_direction_stacking', False))
        policy['cooldown_seconds'] = max(0, int(policy.get('cooldown_seconds') or 0))

        enabled_codes = [str(item.get('code') or '').upper() for item in strategies if item.get('enabled')]
        if controls['strategy_mode'] == 'single' and selected_strategy:
            effective_codes = [selected_strategy]
        elif controls['strategy_mode'] == 'multi_stack':
            effective_codes = [code for code in selected_strategy_codes if code in enabled_codes]
        else:
            effective_codes = enabled_codes or ([selected_strategy] if selected_strategy else [])
        if not effective_codes and enabled_codes:
            effective_codes = [enabled_codes[0]]
        controls['effective_strategy_codes'] = effective_codes

        effective_indicators: list[str] = []
        controls['single_indicator_execution_ready'] = False
        controls['single_indicator_execution_reason'] = 'Belum live-safe. Evaluator Atlas yang aktif masih strategy-level multi-signal; belum ada order plan yang divalidasi khusus per-indicator.'
        if controls['indicator_mode'] == 'single_indicator_review' and selected_indicator:
            effective_indicators = [selected_indicator]
            controls['execution_blocked'] = True
            controls['execution_block_reason'] = 'Single-indicator mode tetap diblok untuk broker execution. Evaluator strategy Atlas masih multi-signal, jadi satu indikator belum punya edge/risk model/order QA yang cukup untuk live-safe demo execution.'
        else:
            indicator_set: list[str] = []
            for strategy in strategies:
                code = str(strategy.get('code') or '').upper()
                if code not in effective_codes:
                    continue
                indicator_set.extend([str(item) for item in (strategy.get('mandatory_indicators') or []) if item])
                indicator_set.extend([str(item) for item in (strategy.get('optional_indicators') or []) if item])
            effective_indicators = sorted(dict.fromkeys(indicator_set))
            controls['execution_blocked'] = False
            controls['execution_block_reason'] = ''
        controls['effective_indicator_names'] = effective_indicators
        strategy_label = 'Single strategy' if controls['strategy_mode'] == 'single' else ('Selected multi-strategy stack' if controls['strategy_mode'] == 'multi_stack' else 'Enabled stack')
        indicator_label = 'Single indicator review' if controls['indicator_mode'] == 'single_indicator_review' else 'Strategy default stack'
        policy_label = f"policy total {policy['max_total_open_positions']}, per strategy {policy['max_positions_per_strategy']}, per symbol {policy['max_positions_per_symbol']}, opposite {policy['opposite_signal_policy']}, same-dir {'allow' if policy['same_direction_stacking'] else 'block'}, cooldown {policy['cooldown_seconds']}s"
        controls['summary'] = f"{strategy_label}: {', '.join(effective_codes) if effective_codes else 'none'} · {indicator_label}: {', '.join(effective_indicators) if effective_indicators else 'none'} · volume {controls['volume_lot']:.2f} lot · {policy_label}"

    def _refresh_mt5_runtime(self, state: dict[str, Any]) -> None:
        mt5_state = state["mt5"]
        snapshot = self.bridge.snapshot(
            mt5_state.get("terminal_path"),
            mt5_state.get("detected_paths"),
            state["symbol"],
        )
        mt5_state["last_runtime_sync"] = snapshot["timestamp"]
        mt5_state["order_execution_enabled"] = snapshot["order_execution_enabled"]
        mt5_state["last_error"] = snapshot["error"]
        mt5_state["package_available"] = bool(snapshot.get("module_available"))
        mt5_state["initialize_mode"] = snapshot.get("initialize_mode") or "not_attempted"
        mt5_state["handshake_verified"] = bool(snapshot["connected"])
        mt5_state["connection"] = {
            "connected": bool(snapshot.get("connected")),
            "initialized": bool(snapshot.get("smoke_test", {}).get("initialize")),
            "authorized": bool(snapshot.get("account")),
            "terminal_connected": bool(snapshot.get("terminal_info")),
            "trade_allowed": bool((snapshot.get("account") or {}).get("trade_allowed")),
            "expert_enabled": bool((snapshot.get("account") or {}).get("trade_expert")),
            "dlls_allowed": not bool((snapshot.get("terminal_info") or {}).get("dlls_disabled", False)),
        }
        mt5_state["module_status"] = "CONNECTED" if snapshot["connected"] else ("PATH_READY" if mt5_state["path_ready"] else "UNVERIFIED")
        mt5_state["mt5_version"] = snapshot["version"]

        if snapshot["connected"]:
            account = snapshot["account"] or {}
            symbol_info = snapshot["symbol"] or {}
            tick = snapshot["tick"] or {}
            terminal_info = snapshot["terminal_info"] or {}
            account_environment = infer_account_environment(login=account.get("login"), server=account.get("server"), company=terminal_info.get("company"))
            mt5_state["account"] = {
                "login": account.get("login", "Unknown"),
                "server": account.get("server", "Unknown"),
                "environment_hint": account_environment,
                "balance": stringify(account.get("balance")),
                "equity": stringify(account.get("equity")),
                "leverage": account.get("leverage", "Unknown"),
                "name": account.get("name", "Unknown"),
                "currency": account.get("currency", "Unknown"),
            }
            mt5_state["terminal"] = {
                "connected": True,
                "version": " / ".join(str(part) for part in snapshot["version"]) if snapshot["version"] else "Unknown",
                "company": terminal_info.get("company", "Unknown"),
                "name": terminal_info.get("name", "Unknown"),
                "trade_allowed": bool(account.get("trade_allowed")),
                "tradeapi_disabled": bool(terminal_info.get("tradeapi_disabled")),
            }
            spread_points = symbol_info.get("spread")
            mt5_state["symbol_profile"] = {
                "requested_symbol": state["symbol"],
                "symbol_found": bool(symbol_info),
                "name": symbol_info.get("name", state["symbol"]),
                "digits": symbol_info.get("digits", "Unknown"),
                "point": stringify(symbol_info.get("point"), 5),
                "trade_mode": normalize_trade_mode(symbol_info.get("trade_mode")),
                "contract_size": stringify(symbol_info.get("trade_contract_size")),
                "volume_min": stringify(symbol_info.get("volume_min"), 2),
                "volume_max": stringify(symbol_info.get("volume_max"), 2),
                "volume_step": stringify(symbol_info.get("volume_step"), 2),
                "trade_stops_level": symbol_info.get("trade_stops_level", 0),
                "trade_freeze_level": symbol_info.get("trade_freeze_level", 0),
                "spread_points": spread_points if spread_points is not None else "Unknown",
                "description": symbol_info.get("description", "Unknown"),
            }
            mt5_state["tick"] = {
                "bid": stringify(tick.get("bid")),
                "ask": stringify(tick.get("ask")),
                "spread_points": spread_points if spread_points is not None else "Unknown",
                "time": tick.get("time"),
            }
            mt5_state["positions_synced"] = len(snapshot["positions"])
            mt5_state["orders_synced"] = len(snapshot["orders"])
            mt5_state["history"] = build_broker_history_view(snapshot, state["symbol"])
            state["positions"] = [
                {
                    "ticket": str(item.get("ticket")),
                    "side": "BUY" if item.get("type") == 0 else "SELL",
                    "strategy": item.get("comment") or "MT5 position",
                    "entry": item.get("price_open"),
                    "current": item.get("price_current"),
                    "sl": item.get("sl"),
                    "tp": item.get("tp"),
                    "lot": item.get("volume"),
                    "status": "OPEN",
                    "progress": stringify(item.get("profit")),
                    "trailing": "Broker-managed" if item.get("sl") else "Not set",
                    "partial": "Live via MT5",
                    "symbol": item.get("symbol"),
                    "profit": item.get("profit"),
                }
                for item in snapshot["positions"]
                if item.get("symbol") == state["symbol"]
            ]
            balance = float(account.get("balance") or 0)
            equity = float(account.get("equity") or 0)
            profit = float(account.get("profit") or 0)
            dd = max(balance - equity, 0)
            dd_pct = (dd / balance * 100) if balance else 0
            state["daily_pnl"] = f"{profit:+.2f} {account.get('currency', 'USD')}"
            state["drawdown"] = f"{dd_pct:.2f}%"
            state["spread"] = f"{spread_points} pts" if spread_points is not None else "Unknown"
            state["mt5_status"] = "CONNECTED"
            state["last_sync"] = now_wib()
            state["last_sync_iso"] = snapshot["timestamp"]
            mt5_state["login_state_hint"] = "Handshake MT5 verified. Account sudah terotorisasi di terminal ini."
            mt5_state["bridge_message"] = (
                f"Connected ke {account.get('server', 'Unknown')} · login {account.get('login', 'Unknown')} · {len(state['positions'])} open {state['symbol']} position(s)."
            )
        else:
            state["account_environment_detected"] = infer_account_environment(
                login=mt5_state.get("account", {}).get("login"),
                server=mt5_state.get("account", {}).get("server"),
                company=mt5_state.get("terminal", {}).get("company"),
            )
            mt5_state["terminal"]["connected"] = False
            mt5_state["positions_synced"] = 0
            mt5_state["orders_synced"] = 0
            mt5_error = snapshot["error"] or "Broker history belum tersedia karena handshake MT5 belum verified."
            if "Service is not available" in mt5_error:
                mt5_state["login_state_hint"] = "Server broker/demo sedang tidak available atau session weekend/offline. Cek terminal MT5 lalu login ulang saat service tersedia."
            elif mt5_state["path_ready"]:
                mt5_state["login_state_hint"] = "Terminal terdeteksi, tapi handshake/otorisasi MT5 belum sukses."
            else:
                mt5_state["login_state_hint"] = "Path terminal belum confirmed."
            mt5_state["history"] = {
                "available": False,
                "lookback_days": MT5_HISTORY_LOOKBACK_DAYS,
                "closed_trades": [],
                "closed_trade_count": 0,
                "history_order_count": 0,
                "message": mt5_error,
            }
            state["positions"] = []
            state["spread"] = "Unknown"
            state["daily_pnl"] = "$0.00"
            state["drawdown"] = "0.0%"
            state["mt5_status"] = "PATH_READY" if mt5_state["path_ready"] else "DISCOVERY_PENDING"
            mt5_state["bridge_message"] = snapshot["error"] or "MT5 bridge belum verified."


    def _fetch_atr(self, *, terminal_path: str | None, detected_paths: list[str] | None, symbol: str, timeframe_name: str, period: int) -> float | None:
        timeframe = trailing_timeframe_constant(timeframe_name)
        if timeframe is None or period <= 1 or mt5 is None:
            return None
        prepared = self.bridge._prepare_path(terminal_path, detected_paths)
        ok, error, _ = self.bridge._connect(prepared)
        if not ok:
            return None
        try:
            rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, max(period + 5, 25))
            if not rates or len(rates) < period + 1:
                return None
            true_ranges: list[float] = []
            prev_close = None
            for row in rates:
                high = float(row["high"])
                low = float(row["low"])
                close = float(row["close"])
                if prev_close is None:
                    tr = high - low
                else:
                    tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
                true_ranges.append(tr)
                prev_close = close
            window = true_ranges[-period:]
            return sum(window) / len(window) if window else None
        except Exception:
            return None
        finally:
            mt5.shutdown()

    def _refresh_trailing_runtime(self, state: dict[str, Any]) -> None:
        mt5_state = state["mt5"]
        trailing = mt5_state.setdefault("trailing", {})
        now_dt = now_local()
        now_iso = now_dt.isoformat(timespec="seconds")
        now_ts = now_dt.timestamp()
        trailing["last_cycle"] = now_iso
        tickets_state = trailing.setdefault("tickets", {})
        execution_live = bool(trailing.get("enabled")) and state.get("bot_status") == "RUNNING" and mt5_state.get("handshake_verified") and ORDER_EXECUTION_ENABLED
        preview_only = bool(trailing.get("enabled")) and mt5_state.get("handshake_verified") and not execution_live
        trailing["active"] = execution_live

        positions = state.get("positions", [])
        if not mt5_state.get("handshake_verified"):
            trailing["status"] = "inactive"
            trailing["last_action"] = "Trailing idle: MT5 handshake belum verified."
            for position in positions:
                position["trailing"] = trailing_status_label("inactive", "Waiting MT5 handshake")
            return
        if not trailing.get("enabled"):
            trailing["status"] = "inactive"
            trailing["last_action"] = "Trailing dimatikan di state."
            for position in positions:
                position["trailing"] = trailing_status_label("inactive", "Disabled")
            return
        if not positions:
            trailing["status"] = "inactive"
            trailing["last_action"] = "Tidak ada posisi live untuk trailing."
            tickets_state.clear()
            return

        timeframe_name = str(trailing.get("timeframe") or TRAILING_TIMEFRAME).upper()
        atr_period = int(trailing.get("atr_period") or TRAILING_ATR_PERIOD)
        atr_multiplier = float(trailing.get("atr_multiplier") or TRAILING_ATR_MULTIPLIER)
        be_trigger_r = float(trailing.get("be_trigger_r") or TRAILING_BE_TRIGGER_R)
        min_step_points = float(trailing.get("min_step_points") or TRAILING_MIN_STEP_POINTS)
        min_update_seconds = float(trailing.get("min_update_seconds") or TRAILING_MIN_UPDATE_SECONDS)
        cycle_seconds = float(trailing.get("cycle_seconds") or TRAILING_CYCLE_SECONDS)
        trailing["cycle_seconds"] = cycle_seconds
        point = as_float(mt5_state.get("symbol_profile", {}).get("point")) or 0.01
        digits = int(mt5_state.get("symbol_profile", {}).get("digits") or 2)

        last_eval_ts = as_float(trailing.get("last_eval_ts"))
        cadence_due = last_eval_ts is None or cycle_seconds <= 0 or (now_ts - last_eval_ts) >= cycle_seconds
        atr_value = None
        if cadence_due:
            atr_value = self._fetch_atr(
                terminal_path=mt5_state.get("terminal_path"),
                detected_paths=mt5_state.get("detected_paths"),
                symbol=state.get("symbol", "XAUUSD"),
                timeframe_name=timeframe_name,
                period=atr_period,
            )
            trailing["last_eval_at"] = now_iso
            trailing["last_eval_ts"] = now_ts
        else:
            atr_value = as_float(trailing.get("last_atr"))
            trailing["next_cycle_due_at"] = datetime.fromtimestamp(last_eval_ts + cycle_seconds, tz=now_dt.tzinfo).isoformat(timespec="seconds")

        if atr_value is not None:
            trailing["last_atr"] = atr_value

        actions: list[str] = []
        noops: list[str] = []
        seen_tickets: set[str] = set()
        cycle_status = "inactive"

        for position in positions:
            ticket = str(position.get("ticket"))
            seen_tickets.add(ticket)
            side = str(position.get("side") or "").upper()
            entry = as_float(position.get("entry"))
            current = as_float(position.get("current"))
            current_sl = as_float(position.get("sl"))
            ticket_state = tickets_state.setdefault(ticket, {})
            ticket_state.setdefault("ticket", ticket)
            ticket_state.setdefault("side", side)

            anchor_sl = as_float(ticket_state.get("initial_sl"))
            if anchor_sl is None and current_sl is not None:
                anchor_sl = current_sl
                ticket_state["initial_sl"] = current_sl
                ticket_state["initial_risk"] = round(abs(entry - current_sl), digits) if entry is not None else None
                ticket_state["anchor_source"] = "position_sl_first_seen"

            last_observed_sl = as_float(ticket_state.get("last_observed_sl"))
            last_sent_sl = as_float(ticket_state.get("last_sent_sl"))
            manual_override = False
            if current_sl is not None and last_observed_sl is not None and materially_different(current_sl, last_observed_sl, point, min_step_points):
                if last_sent_sl is None or materially_different(current_sl, last_sent_sl, point, min_step_points):
                    manual_override = True
                    ticket_state["manual_override_at"] = now_iso
                    ticket_state["manual_sl"] = current_sl
                    ticket_state["manual_reason"] = f"Broker SL berubah di luar trailing ke {format_price(current_sl, digits)}."

            risk = abs(entry - anchor_sl) if entry is not None and anchor_sl is not None else None
            if entry is None or current is None or risk is None or risk <= 0:
                ticket_state.update({
                    "status": "inactive",
                    "reason": "Trailing butuh initial SL valid untuk anchor risk.",
                    "last_seen": now_iso,
                    "last_observed_sl": current_sl,
                })
                position["trailing"] = trailing_status_label("inactive", ticket_state.get("reason"))
                noops.append(f"{ticket}: no initial risk anchor")
                continue

            reward = (current - entry) if side == "BUY" else (entry - current)
            rr = reward / risk if risk > 0 else 0.0
            ticket_state["initial_risk"] = round(risk, digits)
            ticket_state["last_observed_sl"] = current_sl
            ticket_state["last_seen"] = now_iso
            ticket_state["rr"] = round(rr, 2)

            if manual_override:
                ticket_state.update({
                    "status": "manual",
                    "reason": ticket_state.get("manual_reason"),
                })
                position["trailing"] = trailing_status_label("manual", ticket_state.get("reason"), rr=rr, candidate=current_sl, digits=digits)
                cycle_status = "manual" if cycle_status == "inactive" else cycle_status
                noops.append(f"{ticket}: manual override detected")
                continue

            if not cadence_due:
                ticket_state.update({
                    "status": "scheduled",
                    "reason": f"Menunggu cadence {cycle_seconds:.1f}s.",
                })
                position["trailing"] = trailing_status_label("scheduled", ticket_state.get("reason"), rr=rr)
                cycle_status = "scheduled" if cycle_status == "inactive" else cycle_status
                continue

            candidate = None
            reasons: list[str] = []
            if rr >= be_trigger_r:
                candidate = entry
                reasons.append(f"BE {be_trigger_r:.1f}R")
            if atr_value and rr > be_trigger_r:
                atr_stop = current - (atr_value * atr_multiplier) if side == "BUY" else current + (atr_value * atr_multiplier)
                if candidate is None:
                    candidate = atr_stop
                elif side == "BUY":
                    candidate = max(candidate, atr_stop)
                else:
                    candidate = min(candidate, atr_stop)
                reasons.append(f"ATR x{atr_multiplier:.1f}")

            if candidate is None:
                ticket_state.update({"status": "armed", "reason": "Trigger belum aktif."})
                position["trailing"] = trailing_status_label("armed", ticket_state.get("reason"), rr=rr)
                cycle_status = "armed" if cycle_status == "inactive" else cycle_status
                continue

            candidate = round_to_digits(candidate, digits)
            if side == "BUY" and candidate is not None and candidate >= current:
                candidate = round_to_digits(current - point, digits)
            if side == "SELL" and candidate is not None and candidate <= current:
                candidate = round_to_digits(current + point, digits)

            if not forward_stop_improvement(side, candidate, current_sl, point, min_step_points):
                ticket_state.update({
                    "status": "inactive",
                    "candidate_sl": candidate,
                    "reason": "SL existing sudah lebih maju atau beda terlalu kecil.",
                })
                position["trailing"] = trailing_status_label("inactive", ticket_state.get("reason"), rr=rr, candidate=candidate, digits=digits)
                noops.append(f"{ticket}: existing SL already ahead")
                continue

            last_sent_at = ticket_state.get("last_sent_at_ts")
            if isinstance(last_sent_at, (int, float)) and now_ts - float(last_sent_at) < min_update_seconds:
                ticket_state.update({
                    "status": "cooldown",
                    "candidate_sl": candidate,
                    "reason": f"Cooldown anti-spam {min_update_seconds:.0f}s masih aktif.",
                })
                position["trailing"] = trailing_status_label("cooldown", ticket_state.get("reason"), rr=rr, candidate=candidate, digits=digits)
                cycle_status = "cooldown"
                continue

            if not execution_live:
                reason = ", ".join(reasons) if reasons else "Candidate siap, execution guard masih aktif."
                ticket_state.update({
                    "status": "preview",
                    "candidate_sl": candidate,
                    "reason": reason,
                })
                position["trailing"] = trailing_status_label("preview", ticket_state.get("reason"), rr=rr, candidate=candidate, digits=digits)
                actions.append(f"{ticket}: preview {format_price(candidate, digits)}")
                cycle_status = "preview"
                continue

            try:
                result = self.bridge.move_position_sltp(
                    configured_path=mt5_state.get("terminal_path"),
                    detected_paths=mt5_state.get("detected_paths"),
                    ticket=int(ticket),
                    symbol=position.get("symbol") or state.get("symbol"),
                    sl=candidate,
                    tp=None,
                )
                broker = result.get("broker", {})
                ticket_state.update({
                    "status": "moved",
                    "candidate_sl": candidate,
                    "last_sent_sl": candidate,
                    "last_sent_at": now_iso,
                    "last_sent_at_ts": now_ts,
                    "reason": ", ".join(reasons),
                    "broker_retcode": broker.get("retcode"),
                    "broker_message": broker.get("message"),
                    "last_observed_sl": candidate,
                })
                position["sl"] = candidate
                position["trailing"] = trailing_status_label("moved", ticket_state.get("reason"), rr=rr, candidate=candidate, digits=digits)
                actions.append(f"{ticket}: moved SL to {format_price(candidate, digits)}")
                cycle_status = "moved"
                self.add_log(f"Trailing moved SL for ticket {ticket} to {format_price(candidate, digits)} ({', '.join(reasons)}).")
            except HTTPException as exc:
                detail = exc.detail if isinstance(exc.detail, str) else json.dumps(exc.detail, ensure_ascii=False)
                ticket_state.update({
                    "status": "failed",
                    "candidate_sl": candidate,
                    "last_error": detail,
                    "reason": "Broker modify gagal.",
                })
                position["trailing"] = trailing_status_label("failed", detail, rr=rr, candidate=candidate, digits=digits)
                actions.append(f"{ticket}: modify failed")
                cycle_status = "failed"
                self.add_log(f"Trailing failed for ticket {ticket}: {detail}")

        stale = [ticket for ticket in list(tickets_state.keys()) if ticket not in seen_tickets]
        for ticket in stale:
            tickets_state.pop(ticket, None)

        trailing["status"] = cycle_status
        if actions:
            trailing["last_action"] = "; ".join(actions)
        elif noops:
            trailing["last_action"] = "; ".join(noops[:3]) + (f" (+{len(noops) - 3} lainnya)" if len(noops) > 3 else "")
        elif cycle_status == "scheduled":
            trailing["last_action"] = f"Trailing cadence aktif. Next evaluation sekitar {trailing.get('next_cycle_due_at')}."
        else:
            trailing["last_action"] = "Trailing monitor idle: tidak ada candidate yang layak dikirim ke broker."

    def build_supervised_strategy_plan(self, *, state: dict[str, Any], strategy_code: str, side: str, volume: float, comment: str | None = None, deviation: int | None = None, signal: dict[str, Any] | None = None) -> dict[str, Any]:
        mt5_state = state["mt5"]
        requested_strategy = (strategy_code or "").strip().upper()
        strategy = next((item for item in state.get("strategies", []) if str(item.get("code") or "").upper() == requested_strategy), None)
        if not strategy:
            raise HTTPException(status_code=404, detail=f"Strategy {strategy_code} not found.")
        if not strategy.get("enabled"):
            raise HTTPException(status_code=409, detail=f"Strategy {requested_strategy} is disabled.")
        if not mt5_state.get("handshake_verified"):
            raise HTTPException(status_code=409, detail="MT5 handshake belum verified.")
        if strategy.get("is_scalping") and not state.get("risk_profile", {}).get("allow_scalping", True):
            raise HTTPException(status_code=409, detail="Scalping dimatikan di risk profile.")
        if signal and str(signal.get('status') or '').lower() != 'ready':
            reason = signal.get('reason') or 'Signal masih guarded.'
            issues = ', '.join(signal.get('guard_issues') or [])
            suffix = f" Guard issues: {issues}." if issues else ''
            raise HTTPException(status_code=409, detail=f"Signal {signal.get('strategy_code') or requested_strategy} belum ready untuk eksekusi. {reason}{suffix}")

        session_context = latest_rows_session_context(None, state.get("risk_profile", {}).get("session_filter") or [])
        if signal and isinstance(signal.get("context"), dict):
            signal_session = signal["context"].get("session_context")
            if isinstance(signal_session, dict):
                session_context = deepcopy(signal_session)
        if not session_context.get("allowed", True):
            allowed_sessions = ", ".join(session_context.get("configured_sessions") or []) or "configured session"
            raise HTTPException(status_code=409, detail=f"Session filter aktif. Sekarang {session_context.get('label')} UTC, sementara eksekusi hanya diizinkan saat {allowed_sessions}.")
        news_context = self._news_guard_context(state)
        if signal and isinstance(signal.get("context"), dict) and isinstance(signal["context"].get("news_guard"), dict):
            news_context = deepcopy(signal["context"]["news_guard"])
        if not news_context.get("allowed", True):
            raise HTTPException(status_code=409, detail=news_context.get("reason") or "News guard aktif. Eksekusi ditahan.")

        symbol = state.get("symbol") or "XAUUSD"
        policy_check = self._evaluate_execution_policy(state=state, strategy_code=requested_strategy, side=side, symbol=symbol, signal=signal)
        if not policy_check['ok']:
            raise HTTPException(status_code=409, detail='; '.join(policy_check['issues']))
        max_open_positions = int(policy_check['limits']['max_total_open_positions'])
        profile = mt5_state.get("symbol_profile", {})
        tick = mt5_state.get("tick", {})
        point = safe_float(profile.get("point"), 0.01)
        digits = int(profile.get("digits") or 2)
        ask = safe_float(tick.get("ask"), 0.0)
        bid = safe_float(tick.get("bid"), 0.0)
        spread_points = safe_float(tick.get("spread_points"), 0.0)
        spread_guard = float(state.get("risk_profile", {}).get("spread_guard_pts", 25) or 25)
        if spread_points <= 0 or ask <= 0 or bid <= 0:
            raise HTTPException(status_code=409, detail="Tick live belum valid untuk supervised execution.")
        if spread_points > spread_guard:
            raise HTTPException(status_code=409, detail=f"Spread {spread_points:.0f} pts di atas guard {spread_guard:.0f} pts.")

        requested_side = side.upper().strip()
        entry_price = ask if requested_side == "BUY" else bid
        style = "SCALPING" if strategy.get("is_scalping") else "INTRADAY"
        baseline_stop_points = 90.0 if style == "SCALPING" else 180.0
        stop_points = max(baseline_stop_points, spread_points * 4.0)
        stop_distance = stop_points * point
        confidence_profile = self._strategy_confidence_profile(requested_strategy)
        rr_floor = float(confidence_profile.get('rr_floor') or 0.0)
        rr_target = max(rr_floor, 1.2 if style == "SCALPING" else 1.8, parse_rr_value(strategy.get("rr"), 1.6 if style == "SCALPING" else 2.0) * 0.6)
        uses_signal_levels = bool(signal and signal.get('entry') and signal.get('sl') and signal.get('tp') and signal.get('direction') == requested_side)
        if uses_signal_levels:
            entry_price = float(signal['entry'])
            sl = float(signal['sl'])
            tp = float(signal['tp'])
            stop_points = abs(entry_price - sl) / point if point > 0 else stop_points
            rr_target = signal.get('rr') or rr_target
        elif requested_side == "BUY":
            sl = round_to_digits(entry_price - stop_distance, digits)
            tp = round_to_digits(entry_price + (stop_distance * rr_target), digits)
        else:
            sl = round_to_digits(entry_price + stop_distance, digits)
            tp = round_to_digits(entry_price - (stop_distance * rr_target), digits)

        rr_metrics = self._rr_metrics(entry=entry_price, sl=sl, tp=tp, digits=digits)
        plan_rr = rr_metrics['rr_raw']
        if plan_rr is not None and plan_rr < rr_floor:
            raise HTTPException(status_code=409, detail=f"RR {plan_rr:.2f} di bawah hard floor {rr_floor:.2f} untuk {requested_strategy}. Plan diblok demi no-trade bias.")

        execution_comment = (comment or f"Src {requested_strategy}")[:31]
        preview = self.bridge.validate_order_request(
            configured_path=mt5_state.get("terminal_path"),
            detected_paths=mt5_state.get("detected_paths"),
            symbol=symbol,
            side=requested_side,
            volume=volume,
            sl=sl,
            tp=tp,
            comment=execution_comment,
            deviation=deviation,
        )
        strategy_view = {
            "code": strategy.get("code"),
            "name": strategy.get("name"),
            "style": style,
            "timeframe": strategy.get("timeframe"),
            "entry_model": strategy.get("entry_model"),
        }
        volume_guidance = build_volume_guidance(state=state, strategy=strategy, signal=signal, requested_volume=volume)
        plan_source = summarize_plan_source(signal, used_signal_levels=uses_signal_levels)
        return {
            "strategy": strategy_view,
            "symbol": symbol,
            "side": requested_side,
            "volume": volume,
            "entry_price": round_to_digits(entry_price, digits),
            "spread_points": round(spread_points, 2),
            "spread_guard_points": round(spread_guard, 2),
            "stop_points": round(stop_points, 2),
            "rr_target": round(rr_target, 2),
            "rr_floor": round(rr_floor, 2),
            "rr": rr_metrics['rr'],
            "risk_distance": rr_metrics['risk'],
            "reward_distance": rr_metrics['reward'],
            "sl": sl,
            "tp": tp,
            "comment": execution_comment,
            "preview": preview,
            "volume_guidance": volume_guidance,
            "plan_source": plan_source,
            "guards": {
                "environment": state.get("environment"),
                "session_authorized": (state.get("auto_trading") or {}).get("session_authorized", False),
                "max_open_positions": max_open_positions,
                "allow_scalping": state.get("risk_profile", {}).get("allow_scalping", True),
                "bot_status": state.get("bot_status"),
                "handshake_verified": mt5_state.get("handshake_verified"),
                "session_context": session_context,
                "news_guard": news_context,
                "rr_floor": round(rr_floor, 2),
                "rr": rr_metrics['rr'],
            },
            "source_strategy_code": requested_strategy,
            "execution_policy": policy_check,
            "signal": signal,
        }

    def execute_supervised_strategy(self, *, strategy_code: str, side: str, volume: float, confirm: bool, comment: str | None = None, deviation: int | None = None, signal_id: str | None = None) -> dict[str, Any]:
        state = self.commit()
        signal = self._find_signal(state, signal_id) if signal_id else None
        plan = self.build_supervised_strategy_plan(state=state, strategy_code=strategy_code, side=side, volume=volume, comment=comment, deviation=deviation, signal=signal)
        if not confirm:
            return {
                "ok": plan["preview"]["ok"],
                "status": "preview",
                "plan": plan,
                "message": "Preview only. Set confirm=true and mode=execute untuk kirim order guarded sesuai environment runtime aktif.",
            }
        if not ORDER_EXECUTION_ENABLED:
            return {
                "ok": plan["preview"]["ok"],
                "status": "guarded",
                "plan": plan,
                "message": state["mt5"]["order_execution_guard"],
            }
        result = self.bridge.send_order(
            configured_path=state["mt5"].get("terminal_path"),
            detected_paths=state["mt5"].get("detected_paths"),
            symbol=plan["symbol"],
            side=plan["side"],
            volume=plan["volume"],
            sl=plan["sl"],
            tp=plan["tp"],
            comment=plan["comment"],
            deviation=deviation,
        )
        self.add_log(f"Supervised auto execution sent for {plan['strategy']['code']} {plan['side']} {plan['symbol']} {plan['volume']:.2f} lot.")
        self.bridge.last_snapshot = None
        return {
            "ok": True,
            "status": "executed",
            "plan": plan,
            "result": result,
            "state": self.commit(),
        }

    def _fetch_rates(self, *, terminal_path: str | None, detected_paths: list[str] | None, symbol: str, timeframe_name: str, count: int) -> list[dict[str, Any]]:
        timeframe = trailing_timeframe_constant(timeframe_name)
        if timeframe is None or count <= 0 or mt5 is None:
            return []
        prepared = self.bridge._prepare_path(terminal_path, detected_paths)
        ok, _, _ = self.bridge._connect(prepared)
        if not ok:
            return []
        try:
            rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, count)
            if rates is None:
                return []
            field_names = list(getattr(getattr(rates, "dtype", None), "names", ()) or [])
            normalized: list[dict[str, Any]] = []
            for row in rates:
                if isinstance(row, dict):
                    payload = dict(row)
                elif hasattr(row, "_asdict"):
                    payload = dict(row._asdict())
                elif field_names:
                    payload = {name: row[name] for name in field_names}
                else:
                    try:
                        payload = dict(row)
                    except (TypeError, ValueError):
                        continue
                clean_row: dict[str, Any] = {}
                for key, value in payload.items():
                    clean_row[str(key)] = value.item() if hasattr(value, "item") else value
                if {"time", "open", "high", "low", "close"}.issubset(clean_row):
                    normalized.append(clean_row)
            return normalized
        except Exception:
            return []
        finally:
            mt5.shutdown()

    def _ema_series(self, values: list[float], period: int) -> list[float]:
        if not values:
            return []
        alpha = 2.0 / (period + 1.0)
        ema = values[0]
        output = []
        for value in values:
            ema = (value * alpha) + (ema * (1.0 - alpha))
            output.append(ema)
        return output

    def _atr_series(self, rows: list[dict[str, Any]], period: int) -> list[float]:
        trs: list[float] = []
        prev_close = None
        for row in rows:
            high = float(row['high'])
            low = float(row['low'])
            close = float(row['close'])
            tr = high - low if prev_close is None else max(high - low, abs(high - prev_close), abs(low - prev_close))
            trs.append(tr)
            prev_close = close
        if not trs:
            return []
        seed = sum(trs[:period]) / min(len(trs), period)
        output: list[float] = []
        atr = seed
        for idx, tr in enumerate(trs):
            if idx < period:
                atr = sum(trs[: idx + 1]) / (idx + 1)
            else:
                atr = ((atr * (period - 1)) + tr) / period
            output.append(atr)
        return output

    def _adx_series(self, rows: list[dict[str, Any]], period: int = 14) -> list[float]:
        if len(rows) < period + 2:
            return []
        plus_dm = [0.0]
        minus_dm = [0.0]
        trs = [0.0]
        for prev, curr in zip(rows[:-1], rows[1:]):
            up = float(curr['high']) - float(prev['high'])
            down = float(prev['low']) - float(curr['low'])
            plus_dm.append(up if up > down and up > 0 else 0.0)
            minus_dm.append(down if down > up and down > 0 else 0.0)
            trs.append(max(float(curr['high']) - float(curr['low']), abs(float(curr['high']) - float(prev['close'])), abs(float(curr['low']) - float(prev['close']))))
        atr = sum(trs[1:period + 1])
        plus = sum(plus_dm[1:period + 1])
        minus = sum(minus_dm[1:period + 1])
        dxs: list[float] = [0.0] * len(rows)
        adx: list[float] = [0.0] * len(rows)
        for idx in range(period, len(rows)):
            if idx > period:
                atr = atr - (atr / period) + trs[idx]
                plus = plus - (plus / period) + plus_dm[idx]
                minus = minus - (minus / period) + minus_dm[idx]
            plus_di = (plus / atr * 100.0) if atr else 0.0
            minus_di = (minus / atr * 100.0) if atr else 0.0
            denom = plus_di + minus_di
            dxs[idx] = (abs(plus_di - minus_di) / denom * 100.0) if denom else 0.0
            if idx == period:
                adx[idx] = sum(dxs[period:idx + 1]) / max(1, len(dxs[period:idx + 1]))
            else:
                adx[idx] = ((adx[idx - 1] * (period - 1)) + dxs[idx]) / period
        return adx

    def _session_vwap(self, rows: list[dict[str, Any]]) -> list[float]:
        cumulative_pv = 0.0
        cumulative_volume = 0.0
        current_day = None
        output: list[float] = []
        for row in rows:
            candle_day = datetime.fromtimestamp(int(row['time'])).date()
            if current_day != candle_day:
                current_day = candle_day
                cumulative_pv = 0.0
                cumulative_volume = 0.0
            typical = (float(row['high']) + float(row['low']) + float(row['close'])) / 3.0
            volume = float(row.get('tick_volume') or row.get('real_volume') or 1.0)
            cumulative_pv += typical * volume
            cumulative_volume += volume
            output.append(cumulative_pv / cumulative_volume if cumulative_volume else typical)
        return output

    def _signal_occurrence_key(self, *, strategy_code: str, status: str, direction: str | None, entry: float | None, sl: float | None, tp: float | None, guard_issues: list[str] | None, context: dict[str, Any] | None, digits: int) -> str:
        marker = {
            'strategy_code': strategy_code,
            'status': status,
            'direction': direction,
            'entry': round_to_digits(entry, digits),
            'sl': round_to_digits(sl, digits),
            'tp': round_to_digits(tp, digits),
            'guard_issues': sorted(guard_issues or []),
            'context': context or {},
        }
        raw = json.dumps(marker, sort_keys=True, ensure_ascii=False, default=str)
        return f"occ_{hashlib.sha1(raw.encode('utf-8')).hexdigest()[:16]}"

    def _signal_identity(self, signal: dict[str, Any] | None) -> tuple[str | None, str | None]:
        if not isinstance(signal, dict):
            return None, None
        signal_id = signal.get('signal_id') or signal.get('id')
        occurrence_key = signal.get('occurrence_key')
        return signal_id, occurrence_key

    def _normalize_signal(self, signal: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(signal, dict):
            return None
        normalized = deepcopy(signal)
        signal_id = normalized.get('signal_id') or normalized.get('id')
        if signal_id:
            normalized['id'] = signal_id
            normalized['signal_id'] = signal_id
        return normalized

    def _signal_registry_view(self, engine: dict[str, Any], signal_id: str | None) -> dict[str, Any] | None:
        if not signal_id:
            return None
        signal = (engine.get('registry') or {}).get(signal_id)
        return self._normalize_signal(signal)

    def _active_policy_positions(self, state: dict[str, Any], *, symbol: str | None = None) -> list[dict[str, Any]]:
        positions = [item for item in state.get('positions', []) if str(item.get('status') or 'OPEN').upper() == 'OPEN']
        if symbol:
            positions = [item for item in positions if str(item.get('symbol') or state.get('symbol') or '').upper() == str(symbol).upper()]
        return positions

    def _evaluate_execution_policy(self, *, state: dict[str, Any], strategy_code: str, side: str, symbol: str, signal: dict[str, Any] | None = None) -> dict[str, Any]:
        controls = state.get('operator_controls', {}) or {}
        policy = controls.get('execution_policy', {}) or {}
        positions = self._active_policy_positions(state)
        symbol_positions = self._active_policy_positions(state, symbol=symbol)
        strategy_positions = [item for item in positions if str(item.get('strategy_code') or item.get('strategy') or '').upper() == strategy_code.upper()]
        same_direction_positions = [item for item in symbol_positions if str(item.get('side') or item.get('type') or '').upper() == side.upper()]
        opposite_positions = [item for item in symbol_positions if str(item.get('side') or item.get('type') or '').upper() and str(item.get('side') or item.get('type') or '').upper() != side.upper()]
        issues: list[str] = []
        limits = {
            'max_total_open_positions': int(policy.get('max_total_open_positions') or state.get('risk_profile', {}).get('max_open_positions', 1) or 1),
            'max_positions_per_strategy': int(policy.get('max_positions_per_strategy') or 1),
            'max_positions_per_symbol': int(policy.get('max_positions_per_symbol') or state.get('risk_profile', {}).get('max_open_positions', 1) or 1),
            'opposite_signal_policy': str(policy.get('opposite_signal_policy') or 'block'),
            'same_direction_stacking': bool(policy.get('same_direction_stacking', False)),
            'cooldown_seconds': int(policy.get('cooldown_seconds') or 0),
        }
        if len(positions) >= limits['max_total_open_positions']:
            issues.append(f"Max total open positions {limits['max_total_open_positions']} reached.")
        if len(strategy_positions) >= limits['max_positions_per_strategy']:
            issues.append(f"Strategy {strategy_code} already at {limits['max_positions_per_strategy']} open position(s).")
        if len(symbol_positions) >= limits['max_positions_per_symbol']:
            issues.append(f"Symbol {symbol} already at {limits['max_positions_per_symbol']} open position(s).")
        if opposite_positions and limits['opposite_signal_policy'] == 'block':
            issues.append(f"Opposite-direction position already open on {symbol}; policy blocks hedge/flip overlap.")
        if same_direction_positions and not limits['same_direction_stacking']:
            issues.append(f"Same-direction stacking blocked on {symbol} for {side}.")
        last_execution = (state.get('auto_trading') or {}).get('last_execution_at')
        if last_execution and limits['cooldown_seconds'] > 0:
            try:
                elapsed = (now_local() - datetime.fromisoformat(last_execution)).total_seconds()
            except ValueError:
                elapsed = limits['cooldown_seconds']
            if elapsed < limits['cooldown_seconds']:
                issues.append(f"Cooldown active for {max(limits['cooldown_seconds'] - elapsed, 0):.0f}s.")
        return {
            'ok': not issues,
            'issues': issues,
            'limits': limits,
            'position_counts': {
                'total': len(positions),
                'strategy': len(strategy_positions),
                'symbol': len(symbol_positions),
                'same_direction_symbol': len(same_direction_positions),
                'opposite_direction_symbol': len(opposite_positions),
            },
            'source_signal_id': signal.get('signal_id') if signal else None,
        }

    def _record_policy_block(self, engine: dict[str, Any], signal: dict[str, Any], policy_check: dict[str, Any]) -> None:
        signal.setdefault('policy_blocks', [])
        record = {
            'time': iso_now(),
            'issues': list(policy_check.get('issues') or []),
            'limits': deepcopy(policy_check.get('limits') or {}),
            'position_counts': deepcopy(policy_check.get('position_counts') or {}),
        }
        signal['policy_blocks'].insert(0, record)
        del signal['policy_blocks'][20:]
        signal['last_policy_block'] = record
        signal['status'] = 'guarded'
        signal['confirm_status'] = 'guarded'
        signal['updated_at'] = iso_now()
        self._append_signal_event(engine, signal, 'policy_blocked', '; '.join(record['issues']) or 'Execution policy blocked signal.', policy_limits=record['limits'])


    def _market_regime_context(self, rows: list[dict[str, Any]], *, atr: list[float] | None = None, adx: list[float] | None = None, point: float = 0.01) -> dict[str, Any]:
        if len(rows) < 24:
            return {
                'label': 'unknown',
                'trend_score': 0.0,
                'range_score': 0.0,
                'allowed': True,
                'reason': 'Market regime belum bisa dibaca karena candle belum cukup.',
                'metrics': {},
            }
        closes = [safe_float(r.get('close'), 0.0) for r in rows]
        highs = [safe_float(r.get('high'), 0.0) for r in rows]
        lows = [safe_float(r.get('low'), 0.0) for r in rows]
        atr_series = atr if atr is not None else self._atr_series(rows, 14)
        adx_series = adx if adx is not None else self._adx_series(rows, 14)
        atr_last = float(atr_series[-1]) if atr_series else max(highs[-1] - lows[-1], point)
        adx_last = float(adx_series[-1]) if adx_series else 0.0
        window = closes[-20:]
        path_move = sum(abs(window[i] - window[i - 1]) for i in range(1, len(window)))
        net_move = abs(window[-1] - window[0])
        efficiency = (net_move / path_move) if path_move > 0 else 0.0
        recent_range = max(highs[-20:]) - min(lows[-20:])
        compression = recent_range / max(atr_last * 6.0, point)
        overlap = sum(max(0.0, min(highs[i], highs[i - 1]) - max(lows[i], lows[i - 1])) for i in range(len(rows) - 9, len(rows)))
        overlap_ratio = overlap / max((sum(max(highs[i] - lows[i], point) for i in range(len(rows) - 9, len(rows)))), point)
        trend_score = max(0.0, min((adx_last - 14.0) / 12.0, 1.0)) * 0.4 + max(0.0, min(efficiency / 0.6, 1.0)) * 0.35 + max(0.0, min((compression - 0.75) / 0.75, 1.0)) * 0.25
        range_score = max(0.0, min((18.0 - adx_last) / 8.0, 1.0)) * 0.35 + max(0.0, min((0.42 - efficiency) / 0.42, 1.0)) * 0.35 + max(0.0, min(overlap_ratio / 0.72, 1.0)) * 0.3
        if trend_score >= 0.58 and adx_last >= 18 and efficiency >= 0.38:
            label = 'trend'
            reason = 'Regime cenderung directional; struktur bergerak cukup efisien.'
        elif range_score >= 0.55 and adx_last <= 18 and efficiency <= 0.42:
            label = 'range'
            reason = 'Regime cenderung sideways/mean-reverting; directional follow-through kurang bersih.'
        else:
            label = 'mixed'
            reason = 'Regime campuran; belum cukup bersih untuk agresif.'
        return {
            'label': label,
            'trend_score': round(trend_score, 2),
            'range_score': round(range_score, 2),
            'allowed': True,
            'reason': reason,
            'metrics': {
                'adx': round(adx_last, 2),
                'atr': round(atr_last, 2),
                'efficiency_ratio': round(efficiency, 2),
                'compression_ratio': round(compression, 2),
                'overlap_ratio': round(overlap_ratio, 2),
                'recent_range': round(recent_range, 2),
            },
        }

    def _strategy_regime_gate(self, strategy_code: str, regime_context: dict[str, Any]) -> dict[str, Any]:
        strategy = str(strategy_code or '').upper()
        risk = self.state.get('risk_profile', {}) or {}
        if not risk.get('market_regime_guard', True):
            return {'passed': True, 'score': 1.0, 'detail': 'Market regime guard dimatikan operator.', 'blocking': False}
        trend_floor = float(risk.get('regime_min_trend_score') or 0.58)
        label = regime_context.get('label') or 'unknown'
        trend_score = float(regime_context.get('trend_score') or 0.0)
        range_score = float(regime_context.get('range_score') or 0.0)
        if strategy == 'RANGE_FADE_VWAP':
            passed = label == 'range' or range_score >= 0.55
            return {
                'passed': passed,
                'score': max(0.0, min(range_score, 1.0)),
                'detail': f"Regime {label}; range score {range_score:.2f}",
                'blocking': True,
            }
        passed = label == 'trend' and trend_score >= trend_floor
        return {
            'passed': passed,
            'score': max(0.0, min(trend_score, 1.0)),
            'detail': f"Regime {label}; trend score {trend_score:.2f} vs floor {trend_floor:.2f}",
            'blocking': True,
        }

    def _news_guard_context(self, state: dict[str, Any], *, signal_time: datetime | None = None) -> dict[str, Any]:
        risk = state.get('risk_profile', {}) or {}
        now_dt = signal_time or now_local()
        context = {
            'enabled': bool(risk.get('news_guard', True)),
            'allowed': True,
            'active_block': None,
            'upcoming_event': None,
            'blackout_minutes_before': int(risk.get('news_blackout_minutes_before') or 0),
            'blackout_minutes_after': int(risk.get('news_blackout_minutes_after') or 0),
            'manual_block_until': risk.get('news_manual_block_until'),
            'reason': 'News guard tidak aktif.',
        }
        if not context['enabled']:
            return context
        manual_block_until = parse_guard_datetime(risk.get('news_manual_block_until'))
        if manual_block_until and now_dt <= manual_block_until:
            minutes_left = max((manual_block_until - now_dt).total_seconds() / 60.0, 0.0)
            context.update({
                'allowed': False,
                'active_block': {'type': 'manual_block', 'until': manual_block_until.isoformat(timespec='seconds'), 'minutes_left': round(minutes_left, 1)},
                'reason': f"Manual news block aktif sampai {manual_block_until.isoformat(timespec='seconds')}.",
            })
            return context
        relevant = {'USD', 'XAU', 'ALL', 'GLOBAL'}
        candidates = []
        for raw in risk.get('news_events') or []:
            if not isinstance(raw, dict) or raw.get('enabled') is False:
                continue
            starts_at = parse_guard_datetime(raw.get('starts_at') or raw.get('time'))
            if not starts_at:
                continue
            impact = str(raw.get('impact') or 'high').lower()
            if impact not in {'high', 'red'}:
                continue
            currency = str(raw.get('currency') or 'USD').upper()
            if currency not in relevant:
                continue
            delta_min = (starts_at - now_dt).total_seconds() / 60.0
            candidates.append({
                'title': str(raw.get('title') or 'High-impact event'),
                'starts_at': starts_at.isoformat(timespec='seconds'),
                'impact': impact,
                'currency': currency,
                'delta_minutes': round(delta_min, 1),
                'note': str(raw.get('note') or ''),
            })
        candidates.sort(key=lambda item: abs(item['delta_minutes']))
        if candidates:
            context['upcoming_event'] = candidates[0]
        before = context['blackout_minutes_before']
        after = context['blackout_minutes_after']
        for event in candidates:
            if -after <= event['delta_minutes'] <= before:
                context.update({
                    'allowed': False,
                    'active_block': {'type': 'scheduled_event', **event},
                    'reason': f"News guard aktif di sekitar {event['title']} ({event['currency']}) {event['delta_minutes']:+.1f} menit dari sekarang.",
                })
                return context
        context['reason'] = 'Tidak ada high-impact event relevan dalam blackout window.'
        return context

    def _strategy_confidence_profile(self, strategy_code: str) -> dict[str, Any]:
        profiles = {
            'BREAKOUT_RETEST_ADX': {'min_score': 62, 'rr_floor': 1.9, 'min_passes': 4},
            'VWAP_PULLBACK_TREND': {'min_score': 64, 'rr_floor': 1.9, 'min_passes': 4},
            'LIQUIDITY_SWEEP_SCALP': {'min_score': 68, 'rr_floor': 1.6, 'min_passes': 5},
            'RANGE_FADE_VWAP': {'min_score': 66, 'rr_floor': 1.4, 'min_passes': 4},
        }
        return deepcopy(profiles.get(str(strategy_code or '').upper(), {'min_score': 65, 'rr_floor': 1.7, 'min_passes': 4}))

    def _rr_metrics(self, *, entry: float | None, sl: float | None, tp: float | None, digits: int = 2) -> dict[str, Any]:
        risk = abs(entry - sl) if entry is not None and sl is not None else None
        reward = abs(tp - entry) if entry is not None and tp is not None else None
        rr = (reward / risk) if risk and reward else None
        return {
            'risk': round(risk, digits) if risk is not None else None,
            'reward': round(reward, digits) if reward is not None else None,
            'rr': round(rr, 2) if rr is not None else None,
            'rr_raw': rr,
        }

    def _confidence_factor(self, *, key: str, label: str, score: float, weight: float, passed: bool, detail: str, blocking: bool = False) -> dict[str, Any]:
        normalized = max(0.0, min(float(score), 1.0))
        factor_weight = max(float(weight), 0.0)
        return {
            'key': key,
            'label': label,
            'score': round(normalized, 3),
            'weight': round(factor_weight, 2),
            'points': round(normalized * factor_weight, 2),
            'passed': bool(passed),
            'blocking': bool(blocking),
            'detail': detail,
        }

    def _confidence_summary(self, *, strategy_code: str, entry: float | None, sl: float | None, tp: float | None, guard_issues: list[str], factors: list[dict[str, Any]], context: dict[str, Any] | None = None) -> dict[str, Any]:
        profile = self._strategy_confidence_profile(strategy_code)
        factor_list = [deepcopy(item) for item in factors if isinstance(item, dict)]
        total_weight = sum(max(float(item.get('weight') or 0.0), 0.0) for item in factor_list)
        earned_points = sum(max(float(item.get('points') or 0.0), 0.0) for item in factor_list)
        confidence_pct = int(round((earned_points / total_weight) * 100.0)) if total_weight > 0 else 0
        confidence_ratio = round(confidence_pct / 100.0, 2)
        passed_count = sum(1 for item in factor_list if item.get('passed'))
        blocking_factors = [item['key'] for item in factor_list if item.get('blocking') and not item.get('passed')]
        reasons = [f"{item['label']}: {item['detail']}" for item in factor_list if item.get('passed')]
        warnings = [f"{item['label']}: {item['detail']}" for item in factor_list if not item.get('passed')]
        rr_metrics = self._rr_metrics(entry=entry, sl=sl, tp=tp)
        rr = rr_metrics['rr_raw']
        rr_floor = float(profile.get('rr_floor') or 0.0)
        if rr is not None and rr < rr_floor:
            blocking_factors.append('rr_floor')
            warnings.insert(0, f"RR floor: RR {rr:.2f} di bawah floor keras {rr_floor:.2f}.")
        return {
            'score': confidence_pct,
            'ratio': confidence_ratio,
            'min_score': int(profile.get('min_score') or 0),
            'min_ratio': round((int(profile.get('min_score') or 0)) / 100.0, 2),
            'min_passes': int(profile.get('min_passes') or 0),
            'passed_count': passed_count,
            'factor_count': len(factor_list),
            'passes_threshold': passed_count >= int(profile.get('min_passes') or 0),
            'rr_floor': round(rr_floor, 2),
            'rr_ok': rr is None or rr >= rr_floor,
            'rr': rr_metrics['rr'],
            'risk_distance': rr_metrics['risk'],
            'reward_distance': rr_metrics['reward'],
            'blocking_factors': blocking_factors,
            'factors': factor_list,
            'reasons': reasons,
            'warnings': warnings,
            'guard_issues': list(guard_issues or []),
            'context_snapshot': deepcopy(context or {}),
        }

    def _apply_confidence_gate(self, *, strategy_code: str, direction: str, entry: float | None, sl: float | None, tp: float | None, digits: int, reason: str, guard_issues: list[str], context: dict[str, Any] | None, factors: list[dict[str, Any]]) -> dict[str, Any]:
        merged_context = deepcopy(context or {})
        summary = self._confidence_summary(strategy_code=strategy_code, entry=entry, sl=sl, tp=tp, guard_issues=guard_issues, factors=factors, context=merged_context)
        merged_context['confidence'] = {
            'score': summary['score'],
            'min_score': summary['min_score'],
            'passed_count': summary['passed_count'],
            'factor_count': summary['factor_count'],
            'rr_floor': summary['rr_floor'],
            'rr': summary['rr'],
            'passes_threshold': summary['passes_threshold'],
            'rr_ok': summary['rr_ok'],
            'blocking_factors': summary['blocking_factors'],
            'factors': summary['factors'],
            'reasons': summary['reasons'],
            'warnings': summary['warnings'],
        }
        effective_guard_issues = list(guard_issues or [])
        if not summary['passes_threshold']:
            effective_guard_issues.append(f"multi_factor_validation:{summary['passed_count']}/{summary['factor_count']}<min{summary['min_passes']}")
        if not summary['rr_ok']:
            effective_guard_issues.append(f"rr_below_floor:{summary['rr']:.2f}<{summary['rr_floor']:.2f}")
        if summary['score'] < summary['min_score']:
            effective_guard_issues.append(f"confidence_below_threshold:{summary['score']}<{summary['min_score']}")
        effective_guard_issues = list(dict.fromkeys(effective_guard_issues))
        status = 'ready' if not effective_guard_issues else 'guarded'
        if status == 'guarded' and summary['score'] < summary['min_score']:
            reason = f"{reason} Confidence {summary['score']}/100 masih di bawah threshold {summary['min_score']}/100, jadi signal ditahan dulu."
        elif status == 'guarded' and not summary['passes_threshold']:
            reason = f"{reason} Konfirmasi multi-factor belum cukup ({summary['passed_count']}/{summary['factor_count']})."
        return self._build_signal(
            strategy_code=strategy_code,
            status=status,
            reason=reason,
            direction=direction,
            entry=entry,
            sl=sl,
            tp=tp,
            confidence=summary['ratio'],
            guard_issues=effective_guard_issues,
            context=merged_context,
            digits=digits,
        )

    def _build_signal(self, *, strategy_code: str, status: str, reason: str, direction: str | None = None, entry: float | None = None, sl: float | None = None, tp: float | None = None, confidence: float = 0.0, guard_issues: list[str] | None = None, context: dict[str, Any] | None = None, digits: int = 2) -> dict[str, Any]:
        rr_metrics = self._rr_metrics(entry=entry, sl=sl, tp=tp, digits=digits)
        rr = rr_metrics['rr']
        strategy_slot = f"{strategy_code}:{direction or 'WAIT'}"
        occurrence_key = self._signal_occurrence_key(
            strategy_code=strategy_code,
            status=status,
            direction=direction,
            entry=entry,
            sl=sl,
            tp=tp,
            guard_issues=guard_issues,
            context=context,
            digits=digits,
        )
        signal_id = f"sig_{hashlib.sha1(occurrence_key.encode('utf-8')).hexdigest()[:12]}"
        now_iso = iso_now()
        return {
            'id': signal_id,
            'signal_id': signal_id,
            'strategy_slot': strategy_slot,
            'occurrence_key': occurrence_key,
            'strategy_code': strategy_code,
            'direction': direction,
            'entry': round_to_digits(entry, digits),
            'sl': round_to_digits(sl, digits),
            'tp': round_to_digits(tp, digits),
            'rr': rr,
            'status': status,
            'confirm_status': 'new',
            'approval_status': 'pending_review' if status in {'ready', 'guarded'} else 'not_actionable',
            'reason': reason,
            'guard_issues': guard_issues or [],
            'confidence': round(confidence, 2),
            'created_at': now_iso,
            'updated_at': now_iso,
            'expires_at': None,
            'context': context or {},
            'scan_hits': 0,
            'history_cursor': None,
        }

    def _append_signal_event(self, engine: dict[str, Any], signal: dict[str, Any], event: str, note: str | None = None, **extra: Any) -> None:
        history = engine.setdefault('history', [])
        sequence = int(engine.get('history_sequence') or 0) + 1
        engine['history_sequence'] = sequence
        signal_id, occurrence_key = self._signal_identity(signal)
        entry = {
            'event_id': f"evt_{sequence:06d}_{uuid.uuid4().hex[:6]}",
            'sequence': sequence,
            'time': iso_now(),
            'signal_id': signal_id,
            'occurrence_key': occurrence_key,
            'strategy_code': signal.get('strategy_code'),
            'direction': signal.get('direction'),
            'status': signal.get('status'),
            'approval_status': signal.get('approval_status'),
            'confirm_status': signal.get('confirm_status'),
            'event': event,
            'note': note or signal.get('reason'),
        }
        entry.update({k: v for k, v in extra.items() if v is not None})
        history.insert(0, entry)
        limit = int(engine.get('history_limit') or 160)
        del history[limit:]
        signal['history_cursor'] = entry['event_id']

    def _register_signal_scan(self, engine: dict[str, Any], signal: dict[str, Any]) -> dict[str, Any]:
        registry = engine.setdefault('registry', {})
        now_iso = iso_now()
        signal = self._normalize_signal(signal) or {}
        signal_id, _ = self._signal_identity(signal)
        existing = deepcopy(registry.get(signal_id) or {})
        previous_latest_id = (engine.get('latest_by_strategy_ids') or {}).get(signal.get('strategy_code'))
        previous_latest = registry.get(previous_latest_id) if previous_latest_id else None
        merged = deepcopy(signal)
        if existing:
            for field in ['created_at', 'confirm_status', 'approval_status', 'approved_at', 'approved_note', 'rejected_at', 'rejected_note', 'previewed_at', 'executed_at', 'execution', 'closed_at', 'close_reason', 'history_cursor']:
                if field in existing:
                    merged[field] = deepcopy(existing.get(field))
            merged['scan_hits'] = int(existing.get('scan_hits') or 0)
        merged['scan_hits'] = int(merged.get('scan_hits') or 0) + 1
        merged['updated_at'] = now_iso
        if merged['status'] in {'ready', 'guarded'} and merged.get('approval_status') in {None, 'not_actionable', 'expired'}:
            merged['approval_status'] = 'pending_review'
        elif merged['status'] not in {'ready', 'guarded'} and merged.get('approval_status') in {None, 'pending_review'}:
            merged['approval_status'] = 'not_actionable'
        registry[signal_id] = deepcopy(merged)
        self._append_signal_event(engine, merged, 'scanned' if existing else 'created', merged.get('reason'), scan_hits=merged.get('scan_hits'))
        registry[signal_id] = deepcopy(merged)
        if previous_latest and previous_latest.get('id') != signal_id and previous_latest.get('status') not in {'executed', 'closed', 'expired'}:
            previous_latest['status'] = 'superseded'
            previous_latest['approval_status'] = 'superseded' if previous_latest.get('approval_status') != 'executed' else previous_latest.get('approval_status')
            previous_latest['updated_at'] = now_iso
            self._append_signal_event(engine, previous_latest, 'superseded', 'Signal occurrence baru mengambil slot strategy ini.', superseded_by=signal_id)
        if existing.get('status') != merged.get('status'):
            self._append_signal_event(engine, merged, merged.get('status') or 'updated', merged.get('reason'), previous_status=existing.get('status'))
        return merged

    def _expire_missing_signals(self, engine: dict[str, Any], active_keys: set[str]) -> None:
        for signal in list((engine.get('registry') or {}).values()):
            signal_id, _ = self._signal_identity(signal)
            if signal_id in active_keys:
                continue
            if signal.get('status') in {'executed', 'closed', 'expired', 'superseded'}:
                continue
            signal['status'] = 'expired'
            signal['approval_status'] = 'expired' if signal.get('approval_status') != 'executed' else signal.get('approval_status')
            signal['expires_at'] = iso_now()
            self._append_signal_event(engine, signal, 'expired', 'Signal tidak muncul lagi pada scan cadence berikutnya.')

    def _evaluate_breakout_retest_adx(self, *, rows: list[dict[str, Any]], tick: dict[str, Any], profile: dict[str, Any], spread_guard: float) -> dict[str, Any]:
        digits = int(profile.get('digits') or 2)
        point = safe_float(profile.get('point'), 0.01)
        if len(rows) < 30:
            return self._build_signal(strategy_code='BREAKOUT_RETEST_ADX', status='waiting', reason='Candle M5 belum cukup untuk evaluasi breakout.', guard_issues=['insufficient_candles'], digits=digits)
        highs = [float(r['high']) for r in rows]
        lows = [float(r['low']) for r in rows]
        adx = self._adx_series(rows, 14)
        atr = self._atr_series(rows, 14)
        last = rows[-1]
        prev = rows[-2]
        prior_high = max(highs[-8:-2])
        prior_low = min(lows[-8:-2])
        last_close = float(last['close'])
        last_low = float(last['low'])
        last_high = float(last['high'])
        current_adx = adx[-1] if adx else 0.0
        prev_adx = adx[-2] if len(adx) > 1 else 0.0
        atr_last = atr[-1] if atr else max(last_high - last_low, point * 50)
        spread_points = safe_float(tick.get('spread_points'), 0.0)
        session_context = latest_rows_session_context(rows, self.state.get('risk_profile', {}).get('session_filter') or [])
        regime_context = self._market_regime_context(rows, atr=atr, adx=adx, point=point)
        regime_gate = self._strategy_regime_gate('BREAKOUT_RETEST_ADX', regime_context)
        news_context = self._news_guard_context(self.state, signal_time=datetime.fromtimestamp(int(last.get('time') or 0), tz=timezone.utc).astimezone(LOCAL_TZ))
        guard_issues = []
        if spread_points > spread_guard:
            guard_issues.append(f'spread_above_guard:{spread_points:.1f}>{spread_guard:.1f}')
        if not session_context.get('allowed', True):
            guard_issues.append(f"session_filter:{session_context.get('label')}->{','.join(session_context.get('configured_sessions') or [])}")
        if not regime_gate.get('passed', True):
            guard_issues.append(f"market_regime:{regime_context.get('label')}:{regime_context.get('trend_score'):.2f}")
        if not news_context.get('allowed', True):
            guard_issues.append('news_event_guard')
        bullish = last_close > prior_high and last_low <= prior_high and current_adx >= 18 and current_adx >= prev_adx
        bearish = last_close < prior_low and last_high >= prior_low and current_adx >= 18 and current_adx >= prev_adx
        context = {'adx': round(current_adx, 2), 'atr': round(atr_last, digits), 'range_high': round(prior_high, digits), 'range_low': round(prior_low, digits), 'session_context': session_context, 'market_regime': regime_context, 'news_guard': news_context}
        if not bullish and not bearish:
            return self._build_signal(strategy_code='BREAKOUT_RETEST_ADX', status='waiting', reason='Belum ada breakout-retest valid + ADX expand.', guard_issues=guard_issues, confidence=max(0.2, min(current_adx / 50.0, 0.55)), context=context, digits=digits)
        direction = 'BUY' if bullish else 'SELL'
        break_level = prior_high if bullish else prior_low
        entry = safe_float(tick.get('ask' if bullish else 'bid'), last_close)
        stop_anchor = min(last_low, float(prev['low']), prior_high) if bullish else max(last_high, float(prev['high']), prior_low)
        sl = stop_anchor - (atr_last * 0.2) if bullish else stop_anchor + (atr_last * 0.2)
        tp = entry + ((entry - sl) * 2.2) if bullish else entry - ((sl - entry) * 2.2)
        break_distance = abs(last_close - break_level) / max(atr_last, point)
        retest_depth = abs((break_level - last_low) if bullish else (last_high - break_level)) / max(atr_last, point)
        adx_expansion = max(min((current_adx - 18.0) / 12.0, 1.0), 0.0)
        rr_value = (((tp - entry) if bullish else (entry - tp)) / max(abs(entry - sl), point))
        rr_floor = float(self._strategy_confidence_profile('BREAKOUT_RETEST_ADX').get('rr_floor') or 0.0)
        factors = [
            self._confidence_factor(key='session_quality', label='Session quality', score=1.0 if session_context.get('allowed', True) else 0.0, weight=15, passed=session_context.get('allowed', True), detail=f"{session_context.get('label')} {'allowed' if session_context.get('allowed', True) else 'blocked'}", blocking=True),
            self._confidence_factor(key='spread_quality', label='Spread quality', score=max(min(1.0 - (spread_points / max(spread_guard, 1.0)), 1.0), 0.0), weight=15, passed=spread_points <= spread_guard, detail=f"{spread_points:.1f} pts vs guard {spread_guard:.1f} pts", blocking=True),
            self._confidence_factor(key='market_regime', label='Market regime', score=regime_gate['score'], weight=12, passed=regime_gate['passed'], detail=regime_gate['detail'], blocking=regime_gate['blocking']),
            self._confidence_factor(key='news_guard', label='News guard', score=1.0 if news_context.get('allowed', True) else 0.0, weight=10, passed=news_context.get('allowed', True), detail=news_context.get('reason') or 'News guard clear', blocking=True),
            self._confidence_factor(key='rr_quality', label='RR floor', score=max(min(rr_value / 2.4, 1.0), 0.0), weight=15, passed=rr_value >= rr_floor, detail=f"RR {rr_value:.2f} vs hard floor {rr_floor:.2f}", blocking=True),
            self._confidence_factor(key='adx_expansion', label='ADX expansion', score=adx_expansion, weight=20, passed=current_adx >= 20 and current_adx >= prev_adx, detail=f"ADX {current_adx:.1f} vs prev {prev_adx:.1f}"),
            self._confidence_factor(key='break_close_strength', label='Break close strength', score=max(min(break_distance / 0.9, 1.0), 0.0), weight=18, passed=break_distance >= 0.25, detail=f"Break distance {break_distance:.2f} ATR dari level"),
            self._confidence_factor(key='retest_hold', label='Retest hold', score=max(min(1.0 - (retest_depth / 0.6), 1.0), 0.0), weight=17, passed=retest_depth <= 0.45, detail=f"Retest depth {retest_depth:.2f} ATR dari level"),
        ]
        context.update({'break_level': round(break_level, digits), 'break_distance_atr': round(break_distance, 2), 'retest_depth_atr': round(retest_depth, 2)})
        reason = 'Breakout level sudah di-close lalu retest masih bertahan dengan ADX naik.' if session_context.get('allowed', True) else f"Setup teknikal ada, tapi sesi {session_context.get('label')} di luar jam eksekusi yang diizinkan."
        return self._apply_confidence_gate(strategy_code='BREAKOUT_RETEST_ADX', direction=direction, entry=entry, sl=sl, tp=tp, digits=digits, reason=reason, guard_issues=guard_issues, context=context, factors=factors)

    def _evaluate_vwap_pullback_trend(self, *, rows: list[dict[str, Any]], tick: dict[str, Any], profile: dict[str, Any], spread_guard: float) -> dict[str, Any]:
        digits = int(profile.get('digits') or 2)
        point = safe_float(profile.get('point'), 0.01)
        if len(rows) < 40:
            return self._build_signal(strategy_code='VWAP_PULLBACK_TREND', status='waiting', reason='Candle M5 belum cukup untuk evaluasi VWAP pullback.', guard_issues=['insufficient_candles'], digits=digits)
        closes = [float(r['close']) for r in rows]
        highs = [float(r['high']) for r in rows]
        lows = [float(r['low']) for r in rows]
        ema20 = self._ema_series(closes, 20)
        ema50 = self._ema_series(closes, 50)
        vwap = self._session_vwap(rows)
        adx = self._adx_series(rows, 14)
        atr = self._atr_series(rows, 14)
        last = rows[-1]
        prev = rows[-2]
        last_close = closes[-1]
        current_adx = adx[-1] if adx else 0.0
        prev_adx = adx[-2] if len(adx) > 1 else 0.0
        atr_last = atr[-1] if atr else max(highs[-1] - lows[-1], point * 50)
        spread_points = safe_float(tick.get('spread_points'), 0.0)
        session_context = latest_rows_session_context(rows, self.state.get('risk_profile', {}).get('session_filter') or [])
        regime_context = self._market_regime_context(rows, atr=atr, adx=adx, point=point)
        regime_gate = self._strategy_regime_gate('VWAP_PULLBACK_TREND', regime_context)
        news_context = self._news_guard_context(self.state, signal_time=datetime.fromtimestamp(int(last.get('time') or 0), tz=timezone.utc).astimezone(LOCAL_TZ))
        guard_issues = []
        if spread_points > spread_guard:
            guard_issues.append(f'spread_above_guard:{spread_points:.1f}>{spread_guard:.1f}')
        if not session_context.get('allowed', True):
            guard_issues.append(f"session_filter:{session_context.get('label')}->{','.join(session_context.get('configured_sessions') or [])}")
        if not regime_gate.get('passed', True):
            guard_issues.append(f"market_regime:{regime_context.get('label')}:{regime_context.get('trend_score'):.2f}")
        if not news_context.get('allowed', True):
            guard_issues.append('news_event_guard')
        trend_up = last_close > ema20[-1] > ema50[-1] and last_close > vwap[-1]
        trend_down = last_close < ema20[-1] < ema50[-1] and last_close < vwap[-1]
        pullback_buy = trend_up and float(last['low']) <= max(vwap[-1], ema20[-1]) and float(prev['close']) >= ema20[-2]
        pullback_sell = trend_down and float(last['high']) >= min(vwap[-1], ema20[-1]) and float(prev['close']) <= ema20[-2]
        context = {'adx': round(current_adx, 2), 'vwap': round(vwap[-1], digits), 'ema20': round(ema20[-1], digits), 'ema50': round(ema50[-1], digits), 'session_context': session_context, 'market_regime': regime_context, 'news_guard': news_context}
        if current_adx < 16 or (not pullback_buy and not pullback_sell):
            return self._build_signal(strategy_code='VWAP_PULLBACK_TREND', status='waiting', reason='Bias trend/pullback ke VWAP belum bersih.', guard_issues=guard_issues, confidence=max(0.18, min(current_adx / 45.0, 0.58)), context=context, digits=digits)
        bullish = pullback_buy
        direction = 'BUY' if bullish else 'SELL'
        entry = safe_float(tick.get('ask' if bullish else 'bid'), last_close)
        zone = min(float(last['low']), vwap[-1], ema20[-1]) if bullish else max(float(last['high']), vwap[-1], ema20[-1])
        sl = zone - (atr_last * 0.35) if bullish else zone + (atr_last * 0.35)
        tp = entry + ((entry - sl) * 2.0) if bullish else entry - ((sl - entry) * 2.0)
        vwap_gap = abs(last_close - vwap[-1]) / max(atr_last, point)
        ema_gap = abs(ema20[-1] - ema50[-1]) / max(atr_last, point)
        continuation = abs(last_close - float(prev['close'])) / max(atr_last, point)
        trend_bias = 1.0 if ((bullish and trend_up) or ((not bullish) and trend_down)) else 0.0
        rr_value = (((tp - entry) if bullish else (entry - tp)) / max(abs(entry - sl), point))
        rr_floor = float(self._strategy_confidence_profile('VWAP_PULLBACK_TREND').get('rr_floor') or 0.0)
        factors = [
            self._confidence_factor(key='session_quality', label='Session quality', score=1.0 if session_context.get('allowed', True) else 0.0, weight=15, passed=session_context.get('allowed', True), detail=f"{session_context.get('label')} {'allowed' if session_context.get('allowed', True) else 'blocked'}", blocking=True),
            self._confidence_factor(key='spread_quality', label='Spread quality', score=max(min(1.0 - (spread_points / max(spread_guard, 1.0)), 1.0), 0.0), weight=15, passed=spread_points <= spread_guard, detail=f"{spread_points:.1f} pts vs guard {spread_guard:.1f} pts", blocking=True),
            self._confidence_factor(key='market_regime', label='Market regime', score=regime_gate['score'], weight=12, passed=regime_gate['passed'], detail=regime_gate['detail'], blocking=regime_gate['blocking']),
            self._confidence_factor(key='news_guard', label='News guard', score=1.0 if news_context.get('allowed', True) else 0.0, weight=10, passed=news_context.get('allowed', True), detail=news_context.get('reason') or 'News guard clear', blocking=True),
            self._confidence_factor(key='rr_quality', label='RR floor', score=max(min(rr_value / 2.2, 1.0), 0.0), weight=15, passed=rr_value >= rr_floor, detail=f"RR {rr_value:.2f} vs hard floor {rr_floor:.2f}", blocking=True),
            self._confidence_factor(key='trend_alignment', label='Trend alignment', score=trend_bias * max(min(ema_gap / 0.8, 1.0), 0.0), weight=18, passed=trend_bias > 0 and ema_gap >= 0.2, detail=f"EMA gap {ema_gap:.2f} ATR, trend {'aligned' if trend_bias else 'mixed'}"),
            self._confidence_factor(key='pullback_quality', label='Pullback quality', score=max(min(1.0 - (vwap_gap / 1.1), 1.0), 0.0), weight=17, passed=vwap_gap <= 0.9, detail=f"Distance to VWAP {vwap_gap:.2f} ATR"),
            self._confidence_factor(key='continuation_trigger', label='Continuation trigger', score=max(min(continuation / 0.7, 1.0), 0.0), weight=10, passed=continuation >= 0.2, detail=f"Last close shift {continuation:.2f} ATR"),
            self._confidence_factor(key='adx_strength', label='ADX strength', score=max(min((current_adx - 16.0) / 10.0, 1.0), 0.0), weight=10, passed=current_adx >= 18 and current_adx >= prev_adx, detail=f"ADX {current_adx:.1f} vs prev {prev_adx:.1f}"),
        ]
        context.update({'vwap_gap_atr': round(vwap_gap, 2), 'ema_gap_atr': round(ema_gap, 2), 'continuation_shift_atr': round(continuation, 2)})
        reason = 'Trend session masih sehat dan pullback kembali hormat ke VWAP/EMA zone.' if session_context.get('allowed', True) else f"Setup trend ada, tapi sesi {session_context.get('label')} di luar jam eksekusi yang diizinkan."
        return self._apply_confidence_gate(strategy_code='VWAP_PULLBACK_TREND', direction=direction, entry=entry, sl=sl, tp=tp, digits=digits, reason=reason, guard_issues=guard_issues, context=context, factors=factors)

    def _evaluate_liquidity_sweep_scalp(self, *, rows: list[dict[str, Any]], tick: dict[str, Any], profile: dict[str, Any], spread_guard: float) -> dict[str, Any]:
        digits = int(profile.get('digits') or 2)
        point = safe_float(profile.get('point'), 0.01)
        if len(rows) < 36:
            return self._build_signal(strategy_code='LIQUIDITY_SWEEP_SCALP', status='waiting', reason='Candle belum cukup untuk baca sweep + reclaim session.', guard_issues=['insufficient_candles'], digits=digits)
        highs = [float(r['high']) for r in rows]
        lows = [float(r['low']) for r in rows]
        closes = [float(r['close']) for r in rows]
        adx = self._adx_series(rows, 14)
        atr = self._atr_series(rows, 14)
        vwap = self._session_vwap(rows)
        last = rows[-1]
        prev = rows[-2]
        sweep_high = max(highs[-18:-2])
        sweep_low = min(lows[-18:-2])
        last_close = closes[-1]
        last_high = highs[-1]
        last_low = lows[-1]
        prev_close = closes[-2]
        current_adx = adx[-1] if adx else 0.0
        prev_adx = adx[-2] if len(adx) > 1 else 0.0
        atr_last = atr[-1] if atr else max(last_high - last_low, point * 40)
        spread_points = safe_float(tick.get('spread_points'), 0.0)
        session_context = latest_rows_session_context(rows, self.state.get('risk_profile', {}).get('session_filter') or [])
        regime_context = self._market_regime_context(rows, atr=atr, adx=adx, point=point)
        regime_gate = self._strategy_regime_gate('LIQUIDITY_SWEEP_SCALP', regime_context)
        news_context = self._news_guard_context(self.state, signal_time=datetime.fromtimestamp(int(last.get('time') or 0), tz=timezone.utc).astimezone(LOCAL_TZ))
        guard_issues = []
        if spread_points > spread_guard:
            guard_issues.append(f'spread_above_guard:{spread_points:.1f}>{spread_guard:.1f}')
        if not session_context.get('allowed', True):
            guard_issues.append(f"session_filter:{session_context.get('label')}->{','.join(session_context.get('configured_sessions') or [])}")
        if not regime_gate.get('passed', True):
            guard_issues.append(f"market_regime:{regime_context.get('label')}:{regime_context.get('trend_score'):.2f}")
        if not news_context.get('allowed', True):
            guard_issues.append('news_event_guard')
        sweep_sell = last_high > sweep_high and last_close < sweep_high and last_close < prev_close and last_close <= vwap[-1]
        sweep_buy = last_low < sweep_low and last_close > sweep_low and last_close > prev_close and last_close >= vwap[-1]
        context = {'adx': round(current_adx, 2), 'vwap': round(vwap[-1], digits), 'session_high': round(sweep_high, digits), 'session_low': round(sweep_low, digits), 'session_context': session_context, 'market_regime': regime_context, 'news_guard': news_context}
        if current_adx < 12 or (not sweep_buy and not sweep_sell):
            return self._build_signal(strategy_code='LIQUIDITY_SWEEP_SCALP', status='waiting', reason='Belum ada sweep liquidity yang benar-benar reclaim dan shift.', guard_issues=guard_issues, confidence=max(0.16, min(current_adx / 35.0, 0.56)), context=context, digits=digits)
        bullish = sweep_buy
        direction = 'BUY' if bullish else 'SELL'
        entry = safe_float(tick.get('ask' if bullish else 'bid'), last_close)
        anchor = min(last_low, float(prev['low'])) if bullish else max(last_high, float(prev['high']))
        sl = anchor - (atr_last * 0.15) if bullish else anchor + (atr_last * 0.15)
        tp = entry + ((entry - sl) * 1.6) if bullish else entry - ((sl - entry) * 1.6)
        reclaim_strength = abs(last_close - (sweep_low if bullish else sweep_high)) / max(atr_last, point)
        structure_shift = abs(last_close - prev_close) / max(atr_last, point)
        vwap_distance = abs(last_close - vwap[-1]) / max(atr_last, point)
        rr_value = (((tp - entry) if bullish else (entry - tp)) / max(abs(entry - sl), point))
        rr_floor = float(self._strategy_confidence_profile('LIQUIDITY_SWEEP_SCALP').get('rr_floor') or 0.0)
        factors = [
            self._confidence_factor(key='session_quality', label='Session quality', score=1.0 if session_context.get('allowed', True) else 0.0, weight=15, passed=session_context.get('allowed', True), detail=f"{session_context.get('label')} {'allowed' if session_context.get('allowed', True) else 'blocked'}", blocking=True),
            self._confidence_factor(key='spread_quality', label='Spread quality', score=max(min(1.0 - (spread_points / max(spread_guard, 1.0)), 1.0), 0.0), weight=18, passed=spread_points <= spread_guard * 0.9, detail=f"{spread_points:.1f} pts vs guard {spread_guard:.1f} pts", blocking=True),
            self._confidence_factor(key='market_regime', label='Market regime', score=regime_gate['score'], weight=12, passed=regime_gate['passed'], detail=regime_gate['detail'], blocking=regime_gate['blocking']),
            self._confidence_factor(key='news_guard', label='News guard', score=1.0 if news_context.get('allowed', True) else 0.0, weight=10, passed=news_context.get('allowed', True), detail=news_context.get('reason') or 'News guard clear', blocking=True),
            self._confidence_factor(key='rr_quality', label='RR floor', score=max(min(rr_value / 1.8, 1.0), 0.0), weight=12, passed=rr_value >= rr_floor, detail=f"RR {rr_value:.2f} vs hard floor {rr_floor:.2f}", blocking=True),
            self._confidence_factor(key='reclaim_quality', label='Reclaim quality', score=max(min(reclaim_strength / 0.8, 1.0), 0.0), weight=18, passed=reclaim_strength >= 0.3, detail=f"Reclaim {reclaim_strength:.2f} ATR dari swept level"),
            self._confidence_factor(key='micro_shift', label='Micro structure shift', score=max(min(structure_shift / 0.7, 1.0), 0.0), weight=15, passed=structure_shift >= 0.25, detail=f"Shift close {structure_shift:.2f} ATR vs prev candle"),
            self._confidence_factor(key='vwap_reclaim', label='VWAP alignment', score=max(min(1.0 - (vwap_distance / 1.0), 1.0), 0.0), weight=10, passed=vwap_distance <= 0.9, detail=f"Distance to VWAP {vwap_distance:.2f} ATR"),
            self._confidence_factor(key='adx_support', label='ADX support', score=max(min((current_adx - 12.0) / 8.0, 1.0), 0.0), weight=12, passed=current_adx >= 14 and current_adx >= prev_adx, detail=f"ADX {current_adx:.1f} vs prev {prev_adx:.1f}"),
        ]
        context.update({'swept_level': round(sweep_low if bullish else sweep_high, digits), 'reclaim_strength_atr': round(reclaim_strength, 2), 'structure_shift_atr': round(structure_shift, 2), 'vwap_distance_atr': round(vwap_distance, 2)})
        reason = 'Ada sweep session extreme lalu reclaim cepat dan shift kecil mulai terbentuk.' if session_context.get('allowed', True) else f"Sweep ada, tapi sesi {session_context.get('label')} di luar jam eksekusi yang diizinkan."
        return self._apply_confidence_gate(strategy_code='LIQUIDITY_SWEEP_SCALP', direction=direction, entry=entry, sl=sl, tp=tp, digits=digits, reason=reason, guard_issues=guard_issues, context=context, factors=factors)

    def _evaluate_range_fade_vwap(self, *, rows: list[dict[str, Any]], tick: dict[str, Any], profile: dict[str, Any], spread_guard: float) -> dict[str, Any]:
        digits = int(profile.get('digits') or 2)
        point = safe_float(profile.get('point'), 0.01)
        if len(rows) < 32:
            return self._build_signal(strategy_code='RANGE_FADE_VWAP', status='waiting', reason='Candle belum cukup untuk validasi range fade.', guard_issues=['insufficient_candles'], digits=digits)
        highs = [float(r['high']) for r in rows]
        lows = [float(r['low']) for r in rows]
        closes = [float(r['close']) for r in rows]
        adx = self._adx_series(rows, 14)
        atr = self._atr_series(rows, 14)
        vwap = self._session_vwap(rows)
        last = rows[-1]
        current_adx = adx[-1] if adx else 0.0
        atr_last = atr[-1] if atr else max(highs[-1] - lows[-1], point * 35)
        spread_points = safe_float(tick.get('spread_points'), 0.0)
        range_high = max(highs[-16:-1])
        range_low = min(lows[-16:-1])
        range_mid = (range_high + range_low) / 2
        range_width = max(range_high - range_low, point)
        last_close = closes[-1]
        last_high = highs[-1]
        last_low = lows[-1]
        session_context = latest_rows_session_context(rows, self.state.get('risk_profile', {}).get('session_filter') or [])
        regime_context = self._market_regime_context(rows, atr=atr, adx=adx, point=point)
        regime_gate = self._strategy_regime_gate('RANGE_FADE_VWAP', regime_context)
        news_context = self._news_guard_context(self.state, signal_time=datetime.fromtimestamp(int(last.get('time') or 0), tz=timezone.utc).astimezone(LOCAL_TZ))
        guard_issues = []
        if spread_points > spread_guard:
            guard_issues.append(f'spread_above_guard:{spread_points:.1f}>{spread_guard:.1f}')
        if not session_context.get('allowed', True):
            guard_issues.append(f"session_filter:{session_context.get('label')}->{','.join(session_context.get('configured_sessions') or [])}")
        if not regime_gate.get('passed', True):
            guard_issues.append(f"market_regime:{regime_context.get('label')}:{regime_context.get('range_score'):.2f}")
        if not news_context.get('allowed', True):
            guard_issues.append('news_event_guard')
        if range_width > atr_last * 4.2:
            guard_issues.append('range_too_wide_for_fade')
        near_high_reject = last_high >= range_high - (atr_last * 0.15) and last_close < range_high - (atr_last * 0.08) and last_close > vwap[-1]
        near_low_reject = last_low <= range_low + (atr_last * 0.15) and last_close > range_low + (atr_last * 0.08) and last_close < vwap[-1]
        context = {'adx': round(current_adx, 2), 'vwap': round(vwap[-1], digits), 'range_high': round(range_high, digits), 'range_low': round(range_low, digits), 'session_context': session_context, 'market_regime': regime_context, 'news_guard': news_context}
        if current_adx > 18 or (not near_high_reject and not near_low_reject):
            return self._build_signal(strategy_code='RANGE_FADE_VWAP', status='waiting', reason='Market belum cukup ranging untuk fade ke VWAP.', guard_issues=guard_issues, confidence=max(0.14, 0.5 - max(current_adx - 10, 0.0) / 25.0), context=context, digits=digits)
        bullish = near_low_reject
        direction = 'BUY' if bullish else 'SELL'
        entry = safe_float(tick.get('ask' if bullish else 'bid'), last_close)
        sl = (range_low - atr_last * 0.18) if bullish else (range_high + atr_last * 0.18)
        tp = round_to_digits(vwap[-1], digits)
        edge_distance = abs((range_low - last_low) if bullish else (last_high - range_high)) / max(atr_last, point)
        mean_reversion_room = abs(vwap[-1] - entry) / max(atr_last, point)
        width_score = max(min((atr_last * 4.2 - range_width) / max(atr_last * 2.2, point), 1.0), 0.0)
        rr_value = (((tp - entry) if bullish else (entry - tp)) / max(abs(entry - sl), point))
        rr_floor = float(self._strategy_confidence_profile('RANGE_FADE_VWAP').get('rr_floor') or 0.0)
        factors = [
            self._confidence_factor(key='session_quality', label='Session quality', score=1.0 if session_context.get('allowed', True) else 0.0, weight=15, passed=session_context.get('allowed', True), detail=f"{session_context.get('label')} {'allowed' if session_context.get('allowed', True) else 'blocked'}", blocking=True),
            self._confidence_factor(key='spread_quality', label='Spread quality', score=max(min(1.0 - (spread_points / max(spread_guard, 1.0)), 1.0), 0.0), weight=15, passed=spread_points <= spread_guard, detail=f"{spread_points:.1f} pts vs guard {spread_guard:.1f} pts", blocking=True),
            self._confidence_factor(key='market_regime', label='Market regime', score=regime_gate['score'], weight=12, passed=regime_gate['passed'], detail=regime_gate['detail'], blocking=regime_gate['blocking']),
            self._confidence_factor(key='news_guard', label='News guard', score=1.0 if news_context.get('allowed', True) else 0.0, weight=10, passed=news_context.get('allowed', True), detail=news_context.get('reason') or 'News guard clear', blocking=True),
            self._confidence_factor(key='rr_quality', label='RR floor', score=max(min(rr_value / 1.6, 1.0), 0.0), weight=15, passed=rr_value >= rr_floor, detail=f"RR {rr_value:.2f} vs hard floor {rr_floor:.2f}", blocking=True),
            self._confidence_factor(key='range_quality', label='Range quality', score=width_score, weight=18, passed=range_width <= atr_last * 3.8 and current_adx <= 18, detail=f"Width {range_width / max(atr_last, point):.2f} ATR, ADX {current_adx:.1f}"),
            self._confidence_factor(key='edge_rejection', label='Edge rejection', score=max(min(edge_distance / 0.35, 1.0), 0.0), weight=19, passed=edge_distance >= 0.08, detail=f"Reject depth {edge_distance:.2f} ATR di edge"),
            self._confidence_factor(key='mean_reversion_room', label='Mean reversion room', score=max(min(mean_reversion_room / 1.0, 1.0), 0.0), weight=10, passed=mean_reversion_room >= 0.35, detail=f"Room ke VWAP {mean_reversion_room:.2f} ATR"),
            self._confidence_factor(key='low_trend_pressure', label='Low trend pressure', score=max(min((18.0 - current_adx) / 8.0, 1.0), 0.0), weight=8, passed=current_adx <= 17, detail=f"ADX {current_adx:.1f}"),
        ]
        context.update({'range_width_atr': round(range_width / max(atr_last, point), 2), 'edge_rejection_atr': round(edge_distance, 2), 'mean_reversion_room_atr': round(mean_reversion_room, 2), 'range_mid': round(range_mid, digits)})
        reason = 'Harga reject edge range dan punya ruang mean reversion balik ke VWAP.' if session_context.get('allowed', True) else f"Fade range ada, tapi sesi {session_context.get('label')} di luar jam eksekusi yang diizinkan."
        return self._apply_confidence_gate(strategy_code='RANGE_FADE_VWAP', direction=direction, entry=entry, sl=sl, tp=tp, digits=digits, reason=reason, guard_issues=guard_issues, context=context, factors=factors)

    def _refresh_signal_engine(self, state: dict[str, Any]) -> None:
        engine = state.setdefault('signal_engine', {})
        engine.setdefault('queue', [])
        engine.setdefault('latest_by_strategy', {})
        engine.setdefault('latest_by_strategy_ids', {})
        engine.setdefault('confirmations', {})
        engine.setdefault('registry', {})
        engine.setdefault('history', [])
        engine.setdefault('pending_approvals', [])
        cadence_seconds = max(15, int(engine.get('cadence_seconds') or 45))
        engine['cadence_seconds'] = cadence_seconds
        bot_status = str(state.get('bot_status') or 'PAUSED').upper()
        bot_running = bot_status in {'RUNNING', 'ARMED'}
        engine['bot_running'] = bot_running
        if not engine.get('enabled', True):
            engine['status'] = 'disabled'
            engine['summary'] = 'Signal engine dimatikan.'
            engine['next_scan_due'] = None
            return
        if not bot_running:
            engine['status'] = 'stopped'
            engine['summary'] = 'Bot belum di-Start. Scan signal berhenti sampai operator klik Start.'
            engine['queue'] = []
            engine['pending_approvals'] = []
            engine['latest_signal_id'] = None
            engine['next_scan_due'] = None
            engine['force_scan'] = False
            return
        if not state.get('mt5', {}).get('handshake_verified'):
            engine['status'] = 'armed_waiting_mt5'
            engine['summary'] = 'Bot sudah di-Start, tapi masih menunggu MT5 handshake sebelum scan signal.'
            engine['queue'] = []
            engine['latest_by_strategy'] = {}
            return
        last_scan = engine.get('last_scan')
        due = bool(engine.get('force_scan')) or not bool(engine.get('registry'))
        if not due and last_scan:
            try:
                due = (now_local() - datetime.fromisoformat(last_scan)).total_seconds() >= cadence_seconds
            except ValueError:
                due = True
        elif not due:
            due = True
        if due:
            engine['last_scan_started_at'] = iso_now()
            rows = self._fetch_rates(terminal_path=state['mt5'].get('terminal_path'), detected_paths=state['mt5'].get('detected_paths'), symbol=state.get('symbol', 'XAUUSD'), timeframe_name='M5', count=80)
            if not rows:
                engine['status'] = 'error'
                engine['last_error'] = 'Gagal mengambil candle MT5 untuk evaluasi signal.'
                engine['summary'] = engine['last_error']
                return
            profile = state['mt5'].get('symbol_profile', {})
            tick = state['mt5'].get('tick', {})
            spread_guard = float(state.get('risk_profile', {}).get('spread_guard_pts', 25) or 25)
            runtime_codes = set((state.get('operator_controls') or {}).get('effective_strategy_codes') or [])
            evaluators = {
                'BREAKOUT_RETEST_ADX': lambda: self._evaluate_breakout_retest_adx(rows=rows, tick=tick, profile=profile, spread_guard=spread_guard),
                'VWAP_PULLBACK_TREND': lambda: self._evaluate_vwap_pullback_trend(rows=rows, tick=tick, profile=profile, spread_guard=spread_guard),
                'LIQUIDITY_SWEEP_SCALP': lambda: self._evaluate_liquidity_sweep_scalp(rows=rows, tick=tick, profile=profile, spread_guard=spread_guard),
                'RANGE_FADE_VWAP': lambda: self._evaluate_range_fade_vwap(rows=rows, tick=tick, profile=profile, spread_guard=spread_guard),
            }
            scan_codes = runtime_codes or set(evaluators)
            scanned = [evaluators[code]() for code in evaluators if code in scan_codes]
            active_keys = set()
            latest_by_strategy: dict[str, str] = {}
            for signal in scanned:
                merged = self._register_signal_scan(engine, signal)
                active_keys.add(merged.get('signal_id') or merged.get('id'))
                latest_by_strategy[merged['strategy_code']] = merged.get('signal_id') or merged.get('id')
            self._expire_missing_signals(engine, active_keys)
            engine['active_signal_ids'] = sorted(active_keys)
            engine['latest_by_strategy_ids'] = latest_by_strategy
            engine['last_scan'] = iso_now()
            engine['last_scan_trigger'] = 'manual' if engine.get('force_scan') else 'cadence'
            engine['force_scan'] = False
        registry = engine.get('registry', {})
        self._rebuild_signal_views(engine)
        registry = engine.get('registry', {})
        actionable = deepcopy(engine.get('queue') or [])
        base_scan_time = None
        if engine.get('last_scan'):
            try:
                base_scan_time = datetime.fromisoformat(engine['last_scan'])
            except ValueError:
                base_scan_time = None
        engine['next_scan_due'] = (datetime.fromtimestamp(base_scan_time.timestamp() + cadence_seconds, tz=base_scan_time.tzinfo).isoformat(timespec='seconds') if base_scan_time else None)
        engine['status'] = 'approval_pending' if engine['pending_approvals'] else ('live' if actionable else 'watching')
        engine['last_error'] = None
        engine['summary'] = (
            f"{len(engine['pending_approvals'])} signal menunggu approval operator." if engine['pending_approvals']
            else actionable[0]['reason'] if actionable
            else 'Belum ada signal live yang layak di-review.'
        )

    def _rebuild_signal_views(self, engine: dict[str, Any]) -> None:
        registry = engine.setdefault('registry', {})
        normalized_registry: dict[str, Any] = {}
        for raw_signal in list(registry.values()):
            signal = self._normalize_signal(raw_signal)
            if not signal:
                continue
            signal_id, _ = self._signal_identity(signal)
            if signal_id:
                normalized_registry[signal_id] = signal
        engine['registry'] = normalized_registry
        registry = engine['registry']
        latest_ids: dict[str, str] = {}
        for signal in registry.values():
            strategy_code = signal.get('strategy_code')
            signal_id, _ = self._signal_identity(signal)
            if not strategy_code or not signal_id:
                continue
            candidate = latest_ids.get(strategy_code)
            if candidate is None:
                latest_ids[strategy_code] = signal_id
                continue
            current = registry.get(candidate) or {}
            if str(signal.get('updated_at') or signal.get('created_at') or '') >= str(current.get('updated_at') or current.get('created_at') or ''):
                latest_ids[strategy_code] = signal_id
        engine['latest_by_strategy_ids'] = latest_ids
        active_ids = []
        for signal in registry.values():
            signal_id, _ = self._signal_identity(signal)
            if signal_id and signal.get('status') not in {'superseded', 'expired', 'closed'}:
                active_ids.append(signal_id)
        engine['active_signal_ids'] = sorted(set(active_ids))
        latest_by_strategy = {
            strategy_code: self._signal_registry_view(engine, current_signal_id)
            for strategy_code, current_signal_id in latest_ids.items()
            if self._signal_registry_view(engine, current_signal_id) is not None
        }
        engine['latest_by_strategy'] = latest_by_strategy
        actionable = [deepcopy(signal) for signal in registry.values() if signal.get('status') in {'ready', 'guarded'} and signal.get('confirm_status') != 'closed']
        actionable.sort(key=lambda item: (item.get('confidence', 0.0), item.get('updated_at') or item.get('created_at') or ''), reverse=True)
        engine['queue'] = actionable[:6]
        engine['pending_approvals'] = [deepcopy(s) for s in actionable if s.get('approval_status') == 'pending_review']
        engine['latest_signal_id'] = actionable[0]['signal_id'] if actionable else None

    def _refresh_auto_trading(self, state: dict[str, Any]) -> None:
        auto = state.setdefault('auto_trading', {})
        auto.setdefault('enabled', False)
        auto.setdefault('session_authorized', False)
        auto['allowed'] = AUTO_TRADE_ALLOWED
        auto['demo_only'] = False
        auto['require_mt5_orders_enabled'] = True
        auto['cooldown_seconds'] = float(auto.get('cooldown_seconds') or AUTO_TRADE_COOLDOWN_SECONDS)
        auto['min_confidence'] = float(auto.get('min_confidence') or AUTO_TRADE_MIN_CONFIDENCE)
        controls = state.setdefault('operator_controls', {})
        active_environment = str(state.get('environment') or controls.get('selected_environment') or 'DEMO').upper()
        auto['authorized_environment'] = active_environment if auto.get('session_authorized') else None
        auto['default_volume'] = safe_float(controls.get('volume_lot'), safe_float(auto.get('default_volume'), 0.01))
        auto['status'] = 'disabled'

        if not auto.get('enabled'):
            auto['last_decision'] = f"Auto-trading {active_environment} OFF. Klik Start Bot untuk mengaktifkan session trading runtime ini."
            return
        if not AUTO_TRADE_ALLOWED:
            auto['status'] = 'blocked'
            auto['enabled'] = False
            auto['session_authorized'] = False
            auto['last_decision'] = 'Auto-trading diblok environment flag.'
            return
        if active_environment == 'REAL' and not auto.get('session_authorized'):
            auto['status'] = 'authorization_required'
            auto['last_decision'] = 'REAL mode dipilih tapi belum ada otorisasi session dari Start Bot.'
            return
        if str(state.get('bot_status') or '').upper() != 'RUNNING':
            auto['status'] = 'waiting_start'
            auto['last_decision'] = f"Menunggu Start Bot {active_environment}. Stop/Emergency Stop mematikan scan, trailing, dan auto-trading sampai Start ditekan lagi."
            return
        if controls.get('execution_blocked'):
            auto['status'] = 'guarded'
            auto['last_decision'] = controls.get('execution_block_reason') or 'Operator config sedang memblok eksekusi.'
            return
        if not state.get('mt5', {}).get('handshake_verified'):
            auto['status'] = 'waiting_mt5'
            auto['last_decision'] = 'Menunggu handshake MT5 valid.'
            return
        if not ORDER_EXECUTION_ENABLED:
            auto['status'] = 'guarded'
            auto['last_decision'] = state['mt5'].get('order_execution_guard') or 'MT5 order execution masih guarded.'
            return
        last_attempt = auto.get('last_attempt_at')
        if last_attempt:
            try:
                elapsed = (now_local() - datetime.fromisoformat(last_attempt)).total_seconds()
            except ValueError:
                elapsed = auto['cooldown_seconds']
            if elapsed < auto['cooldown_seconds']:
                auto['status'] = 'cooldown'
                auto['last_decision'] = f"Cooldown auto-trading masih aktif {max(auto['cooldown_seconds'] - elapsed, 0):.0f}s."
                return

        engine = state.setdefault('signal_engine', {})
        registry = engine.setdefault('registry', {})
        queue = [item for item in (engine.get('queue') or []) if item.get('status') == 'ready' and (item.get('confidence') or 0) >= auto['min_confidence']]
        strategy_order = {code: index for index, code in enumerate((controls.get('effective_strategy_codes') or []))}
        queue = sorted(queue, key=lambda item: (strategy_order.get(str(item.get('strategy_code') or '').upper(), 999), -float(item.get('confidence') or 0.0), str(item.get('created_at') or '')))
        if not queue:
            auto['status'] = 'watching'
            auto['last_decision'] = f"Belum ada signal ready dengan confidence >= {auto['min_confidence']:.2f}."
            return

        blocked_reasons = []
        for candidate in queue:
            signal_id = candidate.get('signal_id') or candidate.get('id')
            signal = registry.get(signal_id)
            if not signal:
                blocked_reasons.append('Candidate signal tidak ditemukan di registry.')
                continue
            auto['last_attempt_at'] = iso_now()
            auto['last_signal_id'] = signal_id
            signal['approval_status'] = 'approved'
            signal['approved_at'] = iso_now()
            signal['approved_note'] = f'Auto-approved by active {active_environment} Start Bot session.'
            signal['confirm_status'] = 'executing'
            signal['updated_at'] = iso_now()
            self._append_signal_event(engine, signal, 'approved', signal['approved_note'])

            policy_check = self._evaluate_execution_policy(state=state, strategy_code=signal['strategy_code'], side=signal['direction'], symbol=state.get('symbol', 'XAUUSD'), signal=signal)
            if not policy_check['ok']:
                self._record_policy_block(engine, signal, policy_check)
                registry[signal_id] = signal
                blocked_reasons.append(f"{signal['strategy_code']}: {'; '.join(policy_check['issues'])}")
                continue
            try:
                plan = self.build_supervised_strategy_plan(
                    state=state,
                    strategy_code=signal['strategy_code'],
                    side=signal['direction'],
                    volume=auto['default_volume'],
                    comment=f"Src {signal['strategy_code']}",
                    deviation=None,
                    signal=signal,
                )
                result = self.bridge.send_order(
                    configured_path=state['mt5'].get('terminal_path'),
                    detected_paths=state['mt5'].get('detected_paths'),
                    symbol=plan['symbol'],
                    side=plan['side'],
                    volume=plan['volume'],
                    sl=plan['sl'],
                    tp=plan['tp'],
                    comment=plan['comment'],
                    deviation=None,
                )
                signal['confirm_status'] = 'executed'
                signal['approval_status'] = 'executed'
                signal['executed_at'] = iso_now()
                signal['execution'] = {'broker': result, 'source_strategy_code': signal['strategy_code'], 'execution_policy': deepcopy(plan.get('execution_policy') or {})}
                signal['updated_at'] = iso_now()
                self._append_signal_event(engine, signal, 'executed', f"{active_environment} auto-trading session mengirim order ke broker dari {signal['strategy_code']}.")
                auto['status'] = 'executed'
                auto['last_execution_at'] = iso_now()
                auto['last_decision'] = f"Auto-trading {active_environment} mengirim {signal['strategy_code']} {signal['direction']} {plan['volume']:.2f} lot sesuai urutan strategy aktif."
                self.bridge.last_snapshot = None
                self.add_log(auto['last_decision'])
                registry[signal_id] = signal
                self._rebuild_signal_views(engine)
                return
            except HTTPException as exc:
                detail = exc.detail if isinstance(exc.detail, str) else json.dumps(exc.detail, ensure_ascii=False)
                signal['confirm_status'] = 'guarded'
                signal['updated_at'] = iso_now()
                self._append_signal_event(engine, signal, 'guarded', detail)
                registry[signal_id] = signal
                blocked_reasons.append(f"{signal['strategy_code']}: {detail}")
                continue

        auto['status'] = 'guarded'
        auto['last_decision'] = 'Auto-trading ditahan safeguard: ' + (' | '.join(blocked_reasons) if blocked_reasons else 'Tidak ada candidate yang lolos policy.')
        self._rebuild_signal_views(engine)

    def _refresh_signal_volume_guidance(self, state: dict[str, Any]) -> None:
        engine = state.setdefault('signal_engine', {})
        registry = engine.setdefault('registry', {})
        strategies = {str(item.get('code') or '').upper(): item for item in state.get('strategies', [])}
        for signal_id, raw_signal in list(registry.items()):
            signal = self._normalize_signal(raw_signal)
            if not signal:
                continue
            strategy = strategies.get(str(signal.get('strategy_code') or '').upper())
            signal['volume_guidance'] = build_volume_guidance(state=state, strategy=strategy, signal=signal)
            signal['plan_source'] = summarize_plan_source(signal, used_signal_levels=bool(signal.get('entry') and signal.get('sl') and signal.get('tp')))
            registry[signal_id] = signal
        self._rebuild_signal_views(engine)
        for key in ('queue', 'pending_approvals'):
            engine[key] = [deepcopy(registry.get(item.get('signal_id') or item.get('id')) or item) for item in engine.get(key, [])]
        engine['latest_by_strategy'] = {
            code: deepcopy(registry.get(item.get('signal_id') or item.get('id')) or item)
            for code, item in (engine.get('latest_by_strategy') or {}).items()
            if item
        }

    def _find_signal(self, state: dict[str, Any], signal_id: str) -> dict[str, Any]:
        signal = (state.get('signal_engine', {}).get('registry', {}) or {}).get(signal_id)
        if signal:
            return signal
        raise HTTPException(status_code=404, detail=f'Signal {signal_id} not found.')

    def _mark_signal_status(self, signal_id: str, status: str, **updates: Any) -> dict[str, Any]:
        engine = self.state.setdefault('signal_engine', {})
        confirmations = engine.setdefault('confirmations', {})
        registry = engine.setdefault('registry', {})
        signal = registry.get(signal_id)
        if signal is None:
            raise HTTPException(status_code=404, detail=f'Signal {signal_id} not found.')
        signal = self._normalize_signal(signal) or {}
        signal['confirm_status'] = status
        signal['confirmed_at'] = iso_now()
        signal['updated_at'] = iso_now()
        signal.update({k: v for k, v in updates.items() if v is not None})
        registry[signal_id] = signal
        confirmations[signal_id] = {k: signal.get(k) for k in ['signal_id', 'confirm_status', 'confirmed_at', 'approval_status', 'approved_at', 'approved_note', 'rejected_at', 'rejected_note', 'previewed_at', 'executed_at', 'execution', 'closed_at', 'close_reason']}
        confirmations[signal_id]['signal_id'] = signal_id
        self._append_signal_event(engine, signal, status, updates.get('note') or signal.get('reason'))
        self._rebuild_signal_views(engine)
        return signal

    def set_signal_approval(self, *, signal_id: str, decision: str, note: str | None = None) -> dict[str, Any]:
        state = self.commit()
        signal = self._find_signal(state, signal_id)
        controls = state.get('operator_controls', {}) or {}
        if controls.get('execution_blocked'):
            raise HTTPException(status_code=409, detail=controls.get('execution_block_reason') or 'Operator config sedang memblok eksekusi broker.')
        if signal.get('status') not in {'ready', 'guarded'}:
            raise HTTPException(status_code=409, detail='Hanya signal actionable yang boleh di-approve/reject.')
        if signal.get('approval_status') == 'executed':
            raise HTTPException(status_code=409, detail='Signal sudah dieksekusi; approval tidak bisa diubah.')
        approval_status = 'approved' if decision == 'approve' else 'rejected'
        stamp_key = 'approved_at' if decision == 'approve' else 'rejected_at'
        note_key = 'approved_note' if decision == 'approve' else 'rejected_note'
        signal = self._mark_signal_status(signal_id, 'approved' if decision == 'approve' else 'rejected', approval_status=approval_status, **{stamp_key: iso_now(), note_key: note})
        self.add_log(f"Signal {signal.get('strategy_code')} {signal.get('direction')} {approval_status} operator.")
        return {'ok': True, 'signal': signal, 'state': self.commit(), 'message': f"Signal {approval_status}."}

    def confirm_signal(self, *, signal_id: str, volume: float, mode: str, confirm: bool, comment: str | None = None, deviation: int | None = None) -> dict[str, Any]:
        state = self.commit()
        signal = self._find_signal(state, signal_id)
        controls = state.get('operator_controls', {}) or {}
        if controls.get('execution_blocked') and mode == 'execute':
            raise HTTPException(status_code=409, detail=controls.get('execution_block_reason') or 'Operator config sedang memblok eksekusi broker.')
        if signal.get('status') not in {'ready', 'guarded'}:
            raise HTTPException(status_code=409, detail='Signal belum siap untuk supervised confirm.')
        if mode == 'preview':
            marked = self._mark_signal_status(signal_id, 'previewed', approval_status=signal.get('approval_status'), previewed_at=iso_now(), note='Signal dipreview operator.')
            return {'ok': True, 'status': 'preview', 'signal_status': signal.get('status'), 'confirm_status': marked.get('confirm_status'), 'approval_status': marked.get('approval_status'), 'message': 'Signal dipreview. Approval operator masih dibutuhkan sebelum execute.', 'plan': self.build_supervised_strategy_plan(state=state, strategy_code=signal['strategy_code'], side=signal['direction'], volume=volume, comment=comment, deviation=deviation, signal=signal)}
        if signal.get('approval_status') != 'approved':
            raise HTTPException(status_code=409, detail='Signal belum di-approve operator. Execute diblok.')
        result = self.execute_supervised_strategy(strategy_code=signal['strategy_code'], side=signal['direction'], volume=volume, confirm=confirm, comment=comment, deviation=deviation, signal_id=signal_id)
        lifecycle_status = 'executed' if result.get('status') == 'executed' else ('guarded' if result.get('status') == 'guarded' else 'previewed')
        marked = self._mark_signal_status(signal_id, lifecycle_status, approval_status='executed' if lifecycle_status == 'executed' else signal.get('approval_status'), executed_at=iso_now() if lifecycle_status == 'executed' else None, execution=result.get('result') or result.get('plan'))
        result['signal_status'] = signal.get('status')
        result['confirm_status'] = lifecycle_status
        result['approval_status'] = marked.get('approval_status')
        return result

    def _refresh_metrics(self, state: dict[str, Any]) -> None:
        state["active_strategies"] = sum(1 for item in state["strategies"] if item["enabled"])
        state["bot_mode"] = "AUTO_DEMO" if state.get("auto_trading", {}).get("enabled") else "MANUAL_SAFE"
        open_positions = [item for item in state["positions"] if item["status"] == "OPEN"]
        state["open_positions"] = len(open_positions)
        state["enabled_indicator_count"] = sum(1 for item in state["indicators"] if item["enabled"])
        state["scalping_strategy_count"] = sum(1 for item in state["strategies"] if item.get("is_scalping"))
        state["non_scalping_strategy_count"] = sum(1 for item in state["strategies"] if not item.get("is_scalping"))
        if state["active_strategies"] == 0:
            state["bot_status"] = "PAUSED"

    def _refresh_performance(self, state: dict[str, Any]) -> None:
        performance = state.setdefault("performance", {})
        trades = state.get("trades", [])
        closed_trades = [trade for trade in trades if str(trade.get("result") or "").upper() in {"WIN", "LOSS", "BE"}]
        wins = sum(1 for trade in closed_trades if trade["result"] == "WIN")
        losses = sum(1 for trade in closed_trades if trade["result"] == "LOSS")
        be_count = sum(1 for trade in closed_trades if trade["result"] == "BE")
        total = len(closed_trades)

        pnl_series: list[float] = []
        equity_curve: list[float] = []
        running_equity = 0.0
        peak_equity = 0.0
        max_drawdown = 0.0
        rr_values: list[float] = []
        for trade in closed_trades:
            pnl_value = parse_money(trade.get("pnl"))
            if pnl_value is not None:
                pnl_series.append(pnl_value)
                running_equity += pnl_value
                equity_curve.append(running_equity)
                peak_equity = max(peak_equity, running_equity)
                max_drawdown = max(max_drawdown, peak_equity - running_equity)
            risk_r = as_float(trade.get("risk_r"))
            if risk_r is not None:
                rr_values.append(risk_r)

        gross_profit = sum(value for value in pnl_series if value > 0)
        gross_loss = abs(sum(value for value in pnl_series if value < 0))
        total_pnl = sum(pnl_series)
        avg_pnl = (total_pnl / len(pnl_series)) if pnl_series else 0.0
        profit_factor_value = (gross_profit / gross_loss) if gross_loss > 0 else (float('inf') if gross_profit > 0 else None)
        avg_rr_value = (sum(rr_values) / len(rr_values)) if rr_values else None

        engine = state.get("signal_engine", {}) or {}
        history = engine.get("history", []) or []
        registry = engine.get("registry", {}) or {}
        execution_count = sum(1 for item in history if item.get("event") == "executed")
        signal_closed_count = sum(1 for item in registry.values() if item.get("closed_at"))
        actionable_count = sum(1 for item in history if item.get("event") in {"created", "scanned"} and item.get("status") in {"ready", "guarded"})
        conversion_rate = (execution_count / actionable_count * 100.0) if actionable_count else None

        performance["total_trades"] = len(trades)
        performance["closed_trades"] = total
        performance["win_rate"] = format_percent((wins / total * 100.0) if total else 0.0)
        performance["loss_rate"] = format_percent((losses / total * 100.0) if total else 0.0)
        performance["break_even_rate"] = format_percent((be_count / total * 100.0) if total else 0.0)
        performance["avg_rr"] = format_ratio(avg_rr_value, suffix='R') if rr_values else '—'
        performance["expectancy_r"] = format_ratio(avg_rr_value, digits=2, suffix='R') if rr_values else '—'
        performance["profit_factor"] = ('∞' if profit_factor_value and math.isinf(profit_factor_value) else format_ratio(profit_factor_value, digits=2))
        performance["total_pnl"] = format_money(total_pnl)
        performance["avg_pnl"] = format_money(avg_pnl)
        performance["expectancy_pnl"] = format_money(avg_pnl)
        performance["max_drawdown"] = f"${max_drawdown:.2f}"
        performance["gross_profit"] = format_money(gross_profit)
        performance["gross_loss"] = f"${gross_loss:.2f}"
        performance["execution_count"] = execution_count
        performance["signal_closed_count"] = signal_closed_count
        performance["signal_conversion_rate"] = format_percent(conversion_rate)
        performance["data_freshness"] = "trade+journal+signal-history"
        notes = [
            "WR, loss rate, PnL, PF, avg PnL, dan drawdown diturunkan dari trade journal lokal.",
            "Execution count / conversion diambil dari signal_engine history lokal.",
        ]
        if not rr_values:
            notes.append("Expectancy/avg RR masih terbatas karena trade journal belum simpan risk_r per trade secara konsisten.")
        performance["data_notes"] = notes

    def _refresh_strategies(self, state: dict[str, Any]) -> None:
        strategy_stats: dict[str, dict[str, Any]] = {}
        latest_by_strategy = (state.get("signal_engine", {}) or {}).get("latest_by_strategy", {}) or {}
        for strategy in state["strategies"]:
            strategy["status"] = "ACTIVE" if strategy["enabled"] else "DISABLED"
            strategy["classification"] = "Scalping" if strategy.get("is_scalping") else "Non-scalping"
            related_trades = [trade for trade in state["trades"] if trade["strategy"] == strategy["code"]]
            trade_count = len(related_trades)
            win_count = sum(1 for trade in related_trades if trade["result"] == "WIN")
            loss_count = sum(1 for trade in related_trades if trade["result"] == "LOSS")
            be_count = sum(1 for trade in related_trades if trade["result"] == "BE")
            realized_wr = f"{(win_count / trade_count * 100):.1f}%" if trade_count else "—"
            latest_signal = latest_by_strategy.get(strategy["code"]) or {}
            eval_status = latest_signal.get("status") or "unknown"
            strategy["trade_count"] = trade_count
            strategy["realized_winrate"] = realized_wr
            strategy["wins"] = win_count
            strategy["losses"] = loss_count
            strategy["break_even"] = be_count
            strategy["mandatory_count"] = len(strategy.get("mandatory_indicators", []))
            strategy["optional_count"] = len(strategy.get("optional_indicators", []))
            strategy["session_bias"] = "London/NY preferred" if strategy.get("is_scalping") else "Session-aligned intraday"
            strategy["signal_eval_status"] = eval_status
            strategy["signal_eval_live"] = eval_status != 'scaffolded'
            strategy_stats[strategy["code"]] = {
                "trade_count": trade_count,
                "win_count": win_count,
                "loss_count": loss_count,
                "break_even": be_count,
                "realized_winrate": realized_wr,
            }
        state["strategy_with_live_data_count"] = sum(1 for item in state["strategies"] if item.get("trade_count", 0) > 0)
        state["_strategy_stats"] = strategy_stats

    def _refresh_indicators(self, state: dict[str, Any]) -> None:
        strategy_map = {strategy["code"]: strategy for strategy in state["strategies"]}
        strategy_stats = state.get("_strategy_stats", {})
        for indicator in state["indicators"]:
            used_codes = indicator.get("used_by", [])
            enabled_codes = [code for code in used_codes if strategy_map.get(code, {}).get("enabled")]
            mandatory_on = [code for code in used_codes if indicator["name"] in strategy_map.get(code, {}).get("mandatory_indicators", [])]
            optional_on = [code for code in used_codes if indicator["name"] in strategy_map.get(code, {}).get("optional_indicators", [])]
            related_stats = [strategy_stats[code] for code in used_codes if code in strategy_stats]
            related_trade_count = sum(item["trade_count"] for item in related_stats)
            related_wins = sum(item["win_count"] for item in related_stats)
            live_stats = [strategy_stats[code] for code in enabled_codes if code in strategy_stats]
            live_trade_count = sum(item["trade_count"] for item in live_stats)
            live_wins = sum(item["win_count"] for item in live_stats)
            best_strategy_code = max(
                (code for code in used_codes if code in strategy_stats),
                default=None,
                key=lambda code: strategy_stats[code]["win_count"] / strategy_stats[code]["trade_count"] if strategy_stats[code]["trade_count"] else -1,
            )
            indicator["used_by_enabled"] = len(enabled_codes)
            indicator["strategy_count"] = len(used_codes)
            indicator["mandatory_for_count"] = len(mandatory_on)
            indicator["optional_for_count"] = len(optional_on)
            indicator["related_trade_count"] = related_trade_count
            indicator["live_trade_count"] = live_trade_count
            indicator["usage_success"] = f"{(related_wins / related_trade_count * 100):.1f}%" if related_trade_count else "—"
            indicator["live_usage_success"] = f"{(live_wins / live_trade_count * 100):.1f}%" if live_trade_count else "—"
            indicator["usage_success_label"] = "Agg. WR"
            indicator["top_strategy"] = strategy_map[best_strategy_code]["name"] if best_strategy_code and best_strategy_code in strategy_map else "No linked strategy"
            indicator["top_strategy_wr"] = strategy_stats[best_strategy_code]["realized_winrate"] if best_strategy_code else "—"
        state["indicators_with_live_data_count"] = sum(1 for item in state["indicators"] if item.get("related_trade_count", 0) > 0)
        state["indicator_trade_coverage"] = sum(item.get("related_trade_count", 0) for item in state["indicators"])
        state.pop("_strategy_stats", None)

    def _refresh_trade_filters(self, state: dict[str, Any]) -> None:
        filtered = state["trades"]
        result_filter = state["filters"].get("trade_result", "ALL")
        strategy_filter = state["filters"].get("trade_strategy", "ALL")
        if result_filter != "ALL":
            filtered = [trade for trade in filtered if trade["result"] == result_filter]
        if strategy_filter != "ALL":
            filtered = [trade for trade in filtered if trade["strategy"] == strategy_filter]
        state["filtered_trades"] = filtered

    def _strategy_runtime_profile(self, strategy: dict[str, Any]) -> dict[str, Any]:
        code = str(strategy.get("code") or "").upper()
        mandatory = strategy.get("mandatory_indicators") or []
        optional = strategy.get("optional_indicators") or []
        defaults = {
            "signal_basis": strategy.get("default_setup") or strategy.get("entry_model") or "Strategy config",
            "indicator_params": [],
            "sl_tp_behavior": "SL/TP fallback ikut baseline strategy + RR profile saat belum ada signal level yang valid.",
        }
        profiles = {
            "BREAKOUT_RETEST_ADX": {
                "signal_basis": "Breakout level close valid, retest bertahan, lalu ADX expand untuk konfirmasi strength.",
                "indicator_params": [
                    {"label": "Market structure lookback", "value": "12 candle prior range"},
                    {"label": "ADX threshold", "value": "> 20 + rising"},
                    {"label": "ATR basis", "value": "14 period untuk stop/TP context"},
                    {"label": "Signal timeframe", "value": "M5 live candles, context M15/H1 levels"},
                ],
                "sl_tp_behavior": "Pakai level signal saat breakout-retest valid. Fallback: baseline stop intraday ±180 pts atau 4x spread, TP by RR target.",
            },
            "VWAP_PULLBACK_TREND": {
                "signal_basis": "Bias trend session harus align, pullback ke VWAP/EMA zone masih clean, lalu continuation trigger searah trend.",
                "indicator_params": [
                    {"label": "VWAP", "value": "Session VWAP reclaim / respect"},
                    {"label": "EMA stack", "value": "EMA 20 / 50"},
                    {"label": "ADX threshold", "value": "> 18-20 untuk trend health"},
                    {"label": "Signal timeframe", "value": "M5 live candles"},
                ],
                "sl_tp_behavior": "Pakai level signal saat pullback trend valid. Fallback: baseline intraday stop ±180 pts atau 4x spread, TP by RR target.",
            },
            "LIQUIDITY_SWEEP_SCALP": {
                "signal_basis": "Sweep high/low session harus tereclaim cepat, ada micro structure shift, lalu eksekusi reversal/scalp kecil.",
                "indicator_params": [
                    {"label": "Session sweep lookback", "value": "±24 candle session extreme"},
                    {"label": "VWAP reclaim", "value": "Required for confirmation"},
                    {"label": "ATR basis", "value": "14 period untuk volatility check"},
                    {"label": "Signal timeframe", "value": "M1 / M5 live candles"},
                ],
                "sl_tp_behavior": "Pakai level signal sweep saat valid. Fallback: baseline scalp stop ±90 pts atau 4x spread, TP by RR target.",
            },
            "RANGE_FADE_VWAP": {
                "signal_basis": "Fade edge range ke VWAP hanya saat ADX lemah dan structure benar-benar ranging.",
                "indicator_params": [
                    {"label": "ADX ceiling", "value": "Low / ranging bias"},
                    {"label": "VWAP", "value": "Mean reversion target"},
                    {"label": "Range context", "value": "Session high-low / local range"},
                    {"label": "Signal timeframe", "value": "M1 / M5 live candles"},
                ],
                "sl_tp_behavior": "Pakai range edge invalidation; fallback tetap pakai baseline scalp stop dan RR konservatif.",
            },
        }
        profile = profiles.get(code, defaults)
        return {
            "code": strategy.get("code"),
            "name": strategy.get("name"),
            "enabled": bool(strategy.get("enabled")),
            "priority": strategy.get("priority"),
            "style": "SCALPING" if strategy.get("is_scalping") else "INTRADAY",
            "timeframe": strategy.get("timeframe"),
            "market": strategy.get("market"),
            "signal_basis": profile["signal_basis"],
            "indicator_params": profile["indicator_params"],
            "mandatory_indicators": mandatory,
            "optional_indicators": optional,
            "entry_model": strategy.get("entry_model"),
            "sl_tp_behavior": profile["sl_tp_behavior"],
        }

    def _refresh_runtime_summary(self, state: dict[str, Any]) -> None:
        effective_codes = set((state.get('operator_controls') or {}).get('effective_strategy_codes') or [])
        strategies = sorted(
            [item for item in state.get("strategies", []) if item.get("enabled") and (not effective_codes or str(item.get('code') or '').upper() in effective_codes)],
            key=lambda item: int(item.get("priority") or 999),
        )
        primary_strategy = strategies[0] if strategies else None
        primary_profile = self._strategy_runtime_profile(primary_strategy) if primary_strategy else None
        mt5_state = state.get("mt5", {})
        controls = state.get('operator_controls', {}) or {}
        selected_environment = str(controls.get('selected_environment') or state.get('environment') or 'DEMO').upper()
        state['environment'] = selected_environment
        detected_environment = str(state.get('account_environment_detected') or mt5_state.get('account', {}).get('environment_hint') or 'UNKNOWN').upper()
        requested_volume = safe_float(controls.get('volume_lot'), 0.01)
        volume_guidance = build_volume_guidance(state=state, strategy=primary_strategy, signal=None, requested_volume=requested_volume)
        runtime_strategies = [self._strategy_runtime_profile(item) for item in strategies]
        session_authorized = bool((state.get('auto_trading') or {}).get('session_authorized'))
        guard_items = [
            {
                "label": "Environment selection",
                "status": "PASS" if selected_environment in {'DEMO', 'REAL'} else "BLOCKED",
                "detail": f"Operator memilih mode {selected_environment}. REAL harus dipilih eksplisit sebelum Start Bot.",
            },
            {
                "label": "MT5 handshake",
                "status": "PASS" if mt5_state.get("handshake_verified") else "WAIT",
                "detail": mt5_state.get("login_state_hint") or "Menunggu handshake MT5 valid.",
            },
            {
                "label": "Order execution permission",
                "status": "PASS" if ORDER_EXECUTION_ENABLED else "GUARDED",
                "detail": mt5_state.get("order_execution_guard") or "Execution masih guarded.",
            },
            {
                "label": "Spread guard",
                "status": "PASS" if safe_float(mt5_state.get("tick", {}).get("spread_points"), 0.0) <= float((state.get("risk_profile") or {}).get("spread_guard_pts", 25) or 25) else "WAIT",
                "detail": f"Live {mt5_state.get('tick', {}).get('spread_points', 'Unknown')} pts vs guard {(state.get('risk_profile') or {}).get('spread_guard_pts', 25)} pts.",
            },
            {
                "label": "Open position cap",
                "status": "PASS" if int(state.get("open_positions") or 0) < int((state.get("risk_profile") or {}).get("max_open_positions", 1) or 1) else "BLOCKED",
                "detail": f"Open positions {state.get('open_positions', 0)} / max {(state.get('risk_profile') or {}).get('max_open_positions', 1)}.",
            },
            {
                "label": "REAL session authorization",
                "status": "PASS" if selected_environment == 'DEMO' or session_authorized else "BLOCKED",
                "detail": "REAL auto-trading hanya aktif setelah operator pilih REAL lalu menekan Start Bot sebagai otorisasi session. Tidak ada approval per order.",
            },
            {
                "label": "Account environment hint",
                "status": "PASS" if detected_environment in {'DEMO', 'REAL', 'UNKNOWN'} else "WAIT",
                "detail": f"Hint dari login/server MT5: {detected_environment}. Jika broker tidak menandai jelas, UI akan bilang UNKNOWN dan tetap pakai mode pilihan operator sebagai source of truth runtime.",
            },
            {
                "label": "Operator config guard",
                "status": "BLOCKED" if controls.get('execution_blocked') else "PASS",
                "detail": controls.get('execution_block_reason') or controls.get('summary') or 'Operator config runtime normal.',
            },
        ]
        state["runtime_summary"] = {
            "generated_at": iso_now(),
            "read_only": False,
            "read_only_reason": "Operator config sekarang bisa diatur lewat panel guarded. Summary ini menampilkan source of truth runtime, termasuk mode DEMO/REAL dan status otorisasi session Start Bot.",
            "environment": selected_environment,
            "account_environment_detected": detected_environment,
            "session_authorization": {
                "required": selected_environment == 'REAL',
                "active": session_authorized,
                "scope": selected_environment if session_authorized else None,
                "model": 'session_start_level',
            },
            "symbol": state.get("symbol") or mt5_state.get("symbol_profile", {}).get("requested_symbol") or "XAUUSD",
            "bot_status": state.get("bot_status"),
            "auto_trading_status": (state.get("auto_trading") or {}).get("status"),
            "timeframe": primary_profile.get("timeframe") if primary_profile else "Mixed by strategy",
            "strategy_name": primary_profile.get("name") if primary_profile else "No enabled strategy",
            "strategy_code": primary_profile.get("code") if primary_profile else None,
            "active_strategy_count": len(runtime_strategies),
            "active_strategies": runtime_strategies,
            "strategy_mode": controls.get('strategy_mode'),
            "execution_order": [item.get("code") for item in runtime_strategies],
            "execution_policy": deepcopy(controls.get('execution_policy') or {}),
            "operator_controls": {
                "volume_lot": requested_volume,
                "selected_environment": selected_environment,
                "strategy_mode": controls.get('strategy_mode'),
                "strategy_code": controls.get('strategy_code'),
                "selected_strategy_codes": controls.get('selected_strategy_codes', []),
                "indicator_mode": controls.get('indicator_mode'),
                "single_indicator": controls.get('single_indicator'),
                "effective_strategy_codes": controls.get('effective_strategy_codes', []),
                "effective_indicator_names": controls.get('effective_indicator_names', []),
                "execution_blocked": bool(controls.get('execution_blocked')),
                "execution_block_reason": controls.get('execution_block_reason'),
                "single_indicator_execution_ready": bool(controls.get('single_indicator_execution_ready')),
                "single_indicator_execution_reason": controls.get('single_indicator_execution_reason'),
                "execution_policy": deepcopy(controls.get('execution_policy') or {}),
                "summary": controls.get('summary'),
            },
            "signal_basis": primary_profile.get("signal_basis") if primary_profile else "No active strategy",
            "indicator_basis": {
                "mandatory": primary_profile.get("mandatory_indicators", []) if primary_profile else [],
                "optional": primary_profile.get("optional_indicators", []) if primary_profile else [],
                "params": primary_profile.get("indicator_params", []) if primary_profile else [],
            },
            "volume": {
                "mode": "Operator-config lot (guarded by broker min/max/step)",
                "effective_lot": volume_guidance.get("requested_volume") or volume_guidance.get("recommended_volume"),
                "default_lot": volume_guidance.get("default_volume"),
                "broker_limits": volume_guidance.get("broker_limits"),
                "basis": volume_guidance.get("basis"),
                "explanation": volume_guidance.get("explanation"),
            },
            "sl_tp_behavior": primary_profile.get("sl_tp_behavior") if primary_profile else "No active strategy",
            "spread_guard_points": (state.get("risk_profile") or {}).get("spread_guard_pts", 25),
            "max_open_positions": (state.get("risk_profile") or {}).get("max_open_positions", 1),
            "allow_scalping": bool((state.get("risk_profile") or {}).get("allow_scalping", True)),
            "policy_summary": controls.get('summary'),
            "guard_status": guard_items,
            "guard_summary": "; ".join(f"{item['label']}: {item['status']}" for item in guard_items),
            "runtime_state": {
                "bot": str(state.get('bot_status') or 'UNKNOWN').upper(),
                "signal_engine": str((state.get('signal_engine') or {}).get('status') or 'unknown'),
                "trailing": str((mt5_state.get('trailing') or {}).get('status') or 'unknown'),
                "auto_trading": str((state.get('auto_trading') or {}).get('status') or 'unknown'),
                "runtime_daemon": str((state.get('runtime_daemon') or {}).get('status') or 'unknown'),
            },
            "runtime_daemon": deepcopy(state.get('runtime_daemon') or {}),
            "audit_summary": {
                "broker_history_source": (mt5_state.get('history') or {}).get('source_truth') or 'MT5 runtime snapshot',
                "closed_trade_count": (mt5_state.get('history') or {}).get('closed_trade_count', 0),
                "history_order_count": (mt5_state.get('history') or {}).get('history_order_count', 0),
                "last_runtime_sync": mt5_state.get('last_runtime_sync'),
            },
        }

    def _refresh_readiness(self, state: dict[str, Any]) -> None:
        risk = state["risk_profile"]
        mt5_state = state["mt5"]
        checks = [
            state["active_strategies"] > 0,
            state["enabled_indicator_count"] >= 4,
            risk["risk_per_trade_pct"] <= 1.0,
            risk["max_daily_loss_pct"] <= 2.0,
            risk["max_open_positions"] <= 2,
            risk["spread_guard_pts"] <= 30,
            bool(mt5_state.get("detected_paths")),
            mt5_state.get("path_ready", False),
            mt5_state.get("handshake_verified", False),
            mt5_state.get("symbol_profile", {}).get("symbol_found", False),
        ]
        score = round((sum(1 for check in checks if check) / len(checks)) * 100)
        if mt5_state.get("handshake_verified") and not ORDER_EXECUTION_ENABLED:
            score = min(score, 92)
        state["bot_readiness_score"] = score
        state["bot_ready"] = bool(mt5_state.get("handshake_verified", False))
        state["readiness_label"] = (
            "MT5 live data ready. Order path still guarded." if state["bot_ready"] and not ORDER_EXECUTION_ENABLED else
            "MT5 demo bridge and guarded execution path ready." if state["bot_ready"] and ORDER_EXECUTION_ENABLED else
            "Prepared locally, pending MT5 handshake."
        )
        checklist = state["execution_checklist"]
        checklist[4]["done"] = bool(mt5_state.get("detected_paths"))
        checklist[5]["done"] = mt5_state.get("handshake_verified", False)
        checklist[6]["done"] = mt5_state.get("handshake_verified", False) and ORDER_EXECUTION_ENABLED

    def _sync_signal_position_lifecycle(self, state: dict[str, Any]) -> None:
        engine = state.setdefault('signal_engine', {})
        registry = engine.setdefault('registry', {})
        open_tickets = {str(item.get('ticket')) for item in state.get('positions', []) if item.get('ticket') is not None}
        changed = False
        for signal in registry.values():
            if signal.get('approval_status') != 'executed' or signal.get('closed_at'):
                continue
            execution = signal.get('execution') or {}
            broker = execution.get('broker') or {}
            raw = broker.get('raw') or {}
            ticket = raw.get('order') or raw.get('deal')
            if open_tickets and ticket and str(ticket) in open_tickets:
                continue
            if open_tickets and not ticket:
                continue
            signal['closed_at'] = iso_now()
            signal['close_reason'] = 'Posisi eksekusi sudah tidak terlihat di snapshot broker.'
            signal['status'] = 'closed'
            signal['confirm_status'] = 'closed'
            signal['approval_status'] = 'closed'
            signal['updated_at'] = iso_now()
            self._append_signal_event(engine, signal, 'closed', signal['close_reason'])
            changed = True
        if changed:
            self._rebuild_signal_views(engine)

    def add_log(self, message: str) -> None:
        self.state["activity_log"].insert(0, {"time": now_wib(), "message": message})
        self.state["activity_log"] = self.state["activity_log"][:14]


store = StateStore(STATE_FILE)
store.commit()
app = FastAPI(title="Atlas Trading Dashboard")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(str(TEMPLATES_DIR))


@app.on_event("startup")
def startup_runtime_daemon() -> None:
    store.start_runtime_daemon()


@app.on_event("shutdown")
def shutdown_runtime_daemon() -> None:
    store.stop_runtime_daemon()


def render(request: Request, template_name: str, extra: dict | None = None):
    context = store.get()
    context.update({"request": request, "current_path": request.url.path})
    if extra:
        context.update(extra)
    return templates.TemplateResponse(request, template_name, context)


def find_item(items: list[dict[str, Any]], key: str, value: str) -> dict[str, Any]:
    for item in items:
        if item[key] == value:
            return item
    raise HTTPException(status_code=404, detail=f"Item {value} not found")


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return render(request, "dashboard.html")


@app.get("/strategies", response_class=HTMLResponse)
def strategies(request: Request):
    return render(request, "strategies.html")


@app.get("/indicators", response_class=HTMLResponse)
def indicators(request: Request):
    return render(request, "indicators.html")


@app.get("/trades", response_class=HTMLResponse)
def trades(request: Request):
    return render(request, "trades.html")


@app.get("/performance", response_class=HTMLResponse)
def performance(request: Request):
    return render(request, "performance.html")


@app.post("/api/strategies/{code}/toggle")
def toggle_strategy(code: str, payload: TogglePayload):
    strategy = find_item(store.state["strategies"], "code", code)
    strategy["enabled"] = payload.enabled
    store.add_log(f"Strategy {code} {'enabled' if payload.enabled else 'disabled'}.")
    state = store.commit()
    return {"ok": True, "message": f"Strategy {code} {'ON' if payload.enabled else 'OFF'}.", "state": state}


@app.post("/api/indicators/{code}/toggle")
def toggle_indicator(code: str, payload: TogglePayload):
    indicator = find_item(store.state["indicators"], "code", code)
    indicator["enabled"] = payload.enabled
    store.add_log(f"Indicator {code} {'enabled' if payload.enabled else 'disabled'}.")
    state = store.commit()
    return {"ok": True, "message": f"Indicator {code} {'ON' if payload.enabled else 'OFF'}.", "state": state}


@app.get("/api/strategies/{code}")
def get_strategy(code: str):
    return find_item(store.get()["strategies"], "code", code)


@app.put("/api/strategies/{code}")
def update_strategy(code: str, payload: StrategyUpdate):
    strategy = find_item(store.state["strategies"], "code", code)
    strategy.update(payload.model_dump())
    store.add_log(f"Strategy {code} updated from editor.")
    return {"ok": True, "message": f"Strategy {code} saved.", "state": store.commit()}


@app.get("/api/indicators/{code}")
def get_indicator(code: str):
    return find_item(store.get()["indicators"], "code", code)


@app.put("/api/indicators/{code}")
def update_indicator(code: str, payload: IndicatorUpdate):
    indicator = find_item(store.state["indicators"], "code", code)
    indicator.update(payload.model_dump())
    store.add_log(f"Indicator {code} updated from editor.")
    return {"ok": True, "message": f"Indicator {code} saved.", "state": store.commit()}


@app.put("/api/mt5/config")
def update_mt5_config(payload: MT5ConfigUpdate):
    mt5_state = store.state["mt5"]
    mt5_state["terminal_path"] = payload.terminal_path.strip()
    if payload.login.strip():
        mt5_state["account"]["login"] = payload.login.strip()
    if payload.server.strip():
        mt5_state["account"]["server"] = payload.server.strip()
    if payload.notes.strip():
        mt5_state["login_state_hint"] = payload.notes.strip()
    store.bridge.last_snapshot = None
    store.add_log("MT5 config updated from dashboard.")
    return {"ok": True, "message": "MT5 config saved.", "state": store.commit()}


@app.put("/api/risk-profile")
def update_risk_profile(payload: RiskProfileUpdate):
    store.state["risk_profile"].update(payload.model_dump())
    store.add_log("Risk profile updated.")
    return {"ok": True, "message": "Risk profile saved.", "state": store.commit()}


@app.put("/api/operator-config")
def update_operator_config(payload: OperatorConfigUpdate):
    controls = store.state.setdefault('operator_controls', {})
    controls.update(payload.model_dump(exclude={'max_total_open_positions', 'max_positions_per_strategy', 'max_positions_per_symbol', 'opposite_signal_policy', 'same_direction_stacking', 'cooldown_seconds'}))
    controls['execution_policy'] = {
        'max_total_open_positions': payload.max_total_open_positions,
        'max_positions_per_strategy': payload.max_positions_per_strategy,
        'max_positions_per_symbol': payload.max_positions_per_symbol,
        'opposite_signal_policy': payload.opposite_signal_policy,
        'same_direction_stacking': payload.same_direction_stacking,
        'cooldown_seconds': payload.cooldown_seconds,
    }
    store.state.setdefault('auto_trading', {})['default_volume'] = payload.volume_lot
    controls['selected_environment'] = payload.selected_environment.upper()
    store.state['environment'] = controls['selected_environment']
    store.add_log(f"Operator config updated: env {controls['selected_environment']} · {payload.strategy_mode}/{payload.strategy_code} · selected {','.join(payload.selected_strategy_codes or []) or payload.strategy_code} · {payload.indicator_mode} · {payload.volume_lot:.2f} lot.")
    return {"ok": True, "message": "Operator config saved.", "state": store.commit()}


@app.get("/api/mt5/discovery")
def get_mt5_discovery():
    state = store.commit()
    return {"ok": True, "mt5": state["mt5"], "mt5_status": state["mt5_status"]}


@app.get("/api/mt5/snapshot")
def get_mt5_snapshot():
    return {"ok": True, "state": store.commit()}


@app.get("/api/mt5/readiness")
def get_mt5_readiness():
    state = store.commit()
    mt5_state = state["mt5"]
    smoke = store.bridge.snapshot(
        configured_path=mt5_state.get("terminal_path"),
        detected_paths=mt5_state.get("detected_paths"),
        symbol=state["symbol"],
        force=True,
    )
    error = smoke.get("error")
    service_unavailable = bool(error and "Service is not available" in error)
    return {
        "ok": smoke["handshake_verified"],
        "status": state["mt5_status"],
        "handshake_verified": smoke["handshake_verified"],
        "initialize_mode": smoke.get("initialize_mode"),
        "path_used": smoke.get("path_used"),
        "smoke_test": smoke.get("smoke_test"),
        "account_login": (smoke.get("account") or {}).get("login"),
        "account_server": (smoke.get("account") or {}).get("server"),
        "symbol": state["symbol"],
        "symbol_found": bool(smoke.get("symbol")),
        "tick_time": (smoke.get("tick") or {}).get("time"),
        "spread_points": ((smoke.get("symbol") or {}).get("spread") if smoke.get("symbol") else None),
        "positions_total": len(smoke.get("positions") or []),
        "order_execution_enabled": ORDER_EXECUTION_ENABLED,
        "module_available": bool(smoke.get("module_available")),
        "service_unavailable": service_unavailable,
        "error": error,
        "operator_hint": "Server broker/demo sedang tidak available atau market/session sedang offline." if service_unavailable else None,
        "timestamp": smoke.get("timestamp"),
    }


@app.post("/api/mt5/order-check")
def order_check(payload: OrderPreviewPayload):
    state = store.commit()
    preview = store.bridge.validate_order_request(
        configured_path=state["mt5"].get("terminal_path"),
        detected_paths=state["mt5"].get("detected_paths"),
        symbol=payload.symbol,
        side=payload.side,
        volume=payload.volume,
        sl=payload.sl,
        tp=payload.tp,
        price=payload.price,
        comment=payload.comment,
        deviation=payload.deviation,
    )
    return {
        "ok": preview["ok"],
        "status": preview["status"],
        "preview": preview,
        "execution_enabled": ORDER_EXECUTION_ENABLED,
        "guarded": not ORDER_EXECUTION_ENABLED,
    }


@app.post("/api/mt5/orders")
def create_order(payload: OrderPreviewPayload):
    preview = store.bridge.validate_order_request(
        configured_path=store.state["mt5"].get("terminal_path"),
        detected_paths=store.state["mt5"].get("detected_paths"),
        symbol=payload.symbol,
        side=payload.side,
        volume=payload.volume,
        sl=payload.sl,
        tp=payload.tp,
        comment=payload.comment,
        price=payload.price,
        deviation=payload.deviation,
    )
    if not ORDER_EXECUTION_ENABLED:
        return {"ok": preview["ok"], "status": "guarded", "preview": preview, "message": store.state["mt5"]["order_execution_guard"]}
    result = store.bridge.send_order(
        configured_path=store.state["mt5"].get("terminal_path"),
        detected_paths=store.state["mt5"].get("detected_paths"),
        symbol=payload.symbol,
        side=payload.side,
        volume=payload.volume,
        sl=payload.sl,
        tp=payload.tp,
        comment=payload.comment,
        price=payload.price,
        deviation=payload.deviation,
    )
    store.add_log(f"MT5 order_send submitted for {payload.side} {payload.symbol} {payload.volume} lot.")
    return {"ok": True, "status": "executed", "result": result, "state": store.commit()}


@app.post("/api/mt5/supervised-execution")
def supervised_execution(payload: SupervisedExecutionPayload):
    should_execute = payload.mode == "execute"
    result = store.execute_supervised_strategy(
        strategy_code=payload.strategy_code,
        side=payload.side,
        volume=payload.volume,
        confirm=payload.confirm if should_execute else False,
        comment=payload.comment,
        deviation=payload.deviation,
    )
    if should_execute and not payload.confirm:
        result["message"] = "Execution ditahan. confirm=true wajib untuk live demo order."
    return result


@app.get("/api/signals")
def get_signals():
    state = store.commit()
    return {"ok": True, "signal_engine": state.get("signal_engine", {})}


@app.post("/api/signals/{signal_id}/confirm")
def confirm_signal(signal_id: str, payload: SignalConfirmPayload):
    result = store.confirm_signal(signal_id=signal_id, volume=payload.volume, mode=payload.mode, confirm=payload.confirm, comment=payload.comment, deviation=payload.deviation)
    return result


@app.post("/api/signals/{signal_id}/approval")
def decide_signal_approval(signal_id: str, payload: SignalApprovalPayload):
    return store.set_signal_approval(signal_id=signal_id, decision=payload.decision, note=payload.note)


@app.post("/api/signals/{signal_id}/approve")
def approve_signal(signal_id: str, payload: SignalApprovalNotePayload):
    return store.set_signal_approval(signal_id=signal_id, decision='approve', note=payload.note)


@app.post("/api/signals/{signal_id}/reject")
def reject_signal(signal_id: str, payload: SignalApprovalNotePayload):
    return store.set_signal_approval(signal_id=signal_id, decision='reject', note=payload.note)


@app.post("/api/actions")
def run_action(payload: ActionPayload):
    action = payload.action
    entity_id = payload.entity_id
    message = "Action completed."

    if action == "start_bot":
        state = store.get()
        auto = store.state.setdefault('auto_trading', {})
        controls = store.state.setdefault('operator_controls', {})
        environment = str(controls.get('selected_environment') or state.get('environment') or 'DEMO').upper()
        store.state['environment'] = environment
        if controls.get('execution_blocked'):
            raise HTTPException(status_code=409, detail=controls.get('execution_block_reason') or 'Operator config sedang memblok Start untuk execution live.')
        if not auto.get('allowed', AUTO_TRADE_ALLOWED):
            raise HTTPException(status_code=409, detail='Auto-trading diblok oleh environment flag.')
        auto['enabled'] = True
        auto['session_authorized'] = True
        auto['authorized_environment'] = environment
        auto['status'] = 'armed'
        auto['last_decision'] = f'Operator menekan Start Bot untuk mode {environment}. Setelah bot RUNNING, trading otomatis boleh berjalan tanpa approval per order selama safeguard tetap lolos.'
        store.state.setdefault('signal_engine', {})['force_scan'] = True
        if not state["mt5"]["handshake_verified"]:
            store.state["bot_status"] = "ARMED"
            message = f"Atlas ARMED untuk {environment}. Begitu handshake MT5 valid, loop scan/trailing jalan dan session authorization Start Bot menjadi izin operasional aktif."
        else:
            store.state["bot_status"] = "RUNNING"
            message = f"Atlas RUNNING untuk {environment}. Scan signal, trailing, dan auto-trading sekarang aktif sampai klik Stop Bot atau Emergency Stop."
    elif action in {"pause_bot", "stop_bot"}:
        store.state["bot_status"] = "STOPPED"
        store.state.setdefault('signal_engine', {})['force_scan'] = False
        auto = store.state.setdefault('auto_trading', {})
        auto['enabled'] = False
        auto['session_authorized'] = False
        auto['authorized_environment'] = None
        auto['status'] = 'stopped'
        auto['last_decision'] = 'Stop Bot ditekan operator. Scan, trailing, dan izin auto-trading session dihentikan penuh.'
        message = "Atlas STOPPED. Auto-trading, scan signal, dan trailing berhenti sampai Start Bot diklik lagi."
    elif action == "toggle_auto_trading":
        auto = store.state.setdefault('auto_trading', {})
        next_enabled = not bool(auto.get('enabled'))
        environment = str(store.state.get('environment') or 'DEMO').upper()
        auto['enabled'] = next_enabled
        auto['session_authorized'] = next_enabled
        auto['authorized_environment'] = environment if next_enabled else None
        auto['status'] = 'armed' if next_enabled else 'disabled'
        auto['last_decision'] = f'Auto-trading {environment} diaktifkan. Start Bot akan menjalankan loop dan session authorization level-start.' if next_enabled else 'Auto-trading dimatikan operator.'
        message = f'Auto-trading {environment} ON.' if next_enabled else 'Auto-trading OFF.'
    elif action == "refresh_snapshot":
        store.bridge.last_snapshot = None
        store.state.setdefault('signal_engine', {})['force_scan'] = True
        state = store.commit()
        message = f"Snapshot MT5 refreshed. Status: {state['mt5_status']} · signal scan trigger {state['signal_engine'].get('last_scan_trigger')}."
    elif action == "emergency_stop":
        store.state["bot_status"] = "STOPPED"
        store.state.setdefault('signal_engine', {})['force_scan'] = False
        store.state.setdefault('signal_engine', {})['queue'] = []
        auto = store.state.setdefault('auto_trading', {})
        auto['enabled'] = False
        auto['session_authorized'] = False
        auto['authorized_environment'] = None
        auto['status'] = 'stopped'
        auto['last_decision'] = 'Emergency Stop ditekan operator. Semua loop auto dihentikan, queue dibersihkan, dan izin trading session dicabut.'
        message = "Emergency stop executed. Queue signal dibersihkan, auto-trading dimatikan, dan tidak ada order baru sampai Start Bot baru diberikan."
    elif action == "sync_positions":
        store.bridge.last_snapshot = None
        state = store.commit()
        message = f"Broker sync complete. {state['open_positions']} open position(s) on {state['symbol']}."
    elif action == "rescan_mt5":
        store.bridge.last_snapshot = None
        state = store.commit()
        detected = state["mt5"]["detected_paths"]
        message = f"MT5 rescan complete. Found {len(detected)} candidate path(s)."
    elif action == "validate_mt5_path":
        state = store.commit()
        mt5_state = state["mt5"]
        if mt5_state["handshake_verified"]:
            message = f"Handshake OK via {mt5_state['terminal_path']} · login {mt5_state['account']['login']} @ {mt5_state['account']['server']}"
        elif mt5_state["path_ready"]:
            message = f"Path valid but handshake failed: {mt5_state.get('last_error') or 'unknown error'}"
        else:
            message = "Terminal path belum confirmed. Pakai auto-detect atau isi path exact terminal64.exe."
    elif action == "move_sl" and entity_id:
        params = parse_action_value(payload.value)
        sl = coerce_float(params.get("sl") if "sl" in params else params.get("value"), "sl")
        tp = coerce_float(params.get("tp"), "tp")
        result = store.bridge.move_position_sltp(
            configured_path=store.state["mt5"].get("terminal_path"),
            detected_paths=store.state["mt5"].get("detected_paths"),
            ticket=int(entity_id),
            symbol=store.state["symbol"],
            sl=sl,
            tp=tp,
        )
        broker = result["broker"]
        ticket_state = store.state.setdefault("mt5", {}).setdefault("trailing", {}).setdefault("tickets", {}).setdefault(str(entity_id), {})
        if sl is not None:
            ticket_state["status"] = "manual"
            ticket_state["manual_override_at"] = iso_now()
            ticket_state["manual_sl"] = sl
            ticket_state["manual_reason"] = f"Manual SL move dikirim operator ke {stringify(sl)}."
            ticket_state["last_observed_sl"] = sl
        message = (
            f"SL/TP updated for ticket {entity_id}: "
            f"SL {stringify(result['after']['sl'])}, TP {stringify(result['after']['tp'])} "
            f"({broker.get('retcode_label')} / {broker.get('retcode')})."
        )
        store.add_log(message)
        store.bridge.last_snapshot = None
        state = store.commit()
        return {"ok": True, "message": message, "result": result, "state": state}
    elif action == "partial_close" and entity_id:
        params = parse_action_value(payload.value)
        volume = coerce_float(params.get("volume") if "volume" in params else params.get("value"), "volume")
        if volume is None:
            raise HTTPException(status_code=422, detail="Partial close requires volume.")
        result = store.bridge.close_position(
            configured_path=store.state["mt5"].get("terminal_path"),
            detected_paths=store.state["mt5"].get("detected_paths"),
            ticket=int(entity_id),
            symbol=store.state["symbol"],
            volume=volume,
            deviation=coerce_int(params.get("deviation"), "deviation"),
            comment=(params.get("comment") or "Atlas partial close"),
            partial_only=True,
        )
        broker = result["broker"]
        message = (
            f"Partial close executed for ticket {entity_id}: "
            f"closed {result['closed_volume']:.2f} lot, remaining {result['remaining_volume']:.2f} lot "
            f"({broker.get('retcode_label')} / {broker.get('retcode')})."
        )
        store.add_log(message)
        store.bridge.last_snapshot = None
        state = store.commit()
        return {"ok": True, "message": message, "result": result, "state": state}
    elif action == "close_position" and entity_id:
        result = store.bridge.close_position(
            configured_path=store.state["mt5"].get("terminal_path"),
            detected_paths=store.state["mt5"].get("detected_paths"),
            ticket=int(entity_id),
            symbol=store.state["symbol"],
        )
        broker = result["broker"]
        message = f"Close request executed for ticket {entity_id} ({broker.get('retcode_label')} / {broker.get('retcode')})."
        store.add_log(message)
        store.bridge.last_snapshot = None
        state = store.commit()
        return {"ok": True, "message": message, "result": result, "state": state}
    elif action == "run_backtest":
        message = "Backtest queue tetap lokal. MT5 layer sekarang fokus di connection, snapshot, dan guarded order surface."
    elif action == "save_layout":
        message = "Layout timestamp stored in local state file."
    elif action == "duplicate_strategy" and entity_id:
        strategy = deepcopy(find_item(store.state["strategies"], "code", entity_id))
        strategy["code"] = f"{strategy['code']}_COPY"
        strategy["name"] = f"{strategy['name']} Copy"
        strategy["enabled"] = False
        strategy["status"] = "DISABLED"
        store.state["strategies"].append(strategy)
        message = f"Strategy {entity_id} duplicated."
    elif action == "view_rules" and entity_id:
        strategy = find_item(store.get()["strategies"], "code", entity_id)
        message = f"{strategy['classification']} · Mandatory: {', '.join(strategy['mandatory_indicators'])}. Optional: {', '.join(strategy['optional_indicators'])}."
    elif action == "add_strategy":
        next_id = len(store.state["strategies"]) + 1
        store.state["strategies"].append({
            "code": f"CUSTOM_{next_id}",
            "name": f"Custom Strategy {next_id}",
            "description": "Strategy baru lokal untuk diuji dan diedit dari editor.",
            "enabled": False,
            "priority": next_id,
            "timeframe": "M5",
            "status": "DISABLED",
            "market": "Custom",
            "style": "INTRADAY",
            "is_scalping": False,
            "profile_label": "Custom",
            "entry_model": "Define your trigger.",
            "default_setup": "ATR + structure context",
            "mandatory_indicators": ["Market Structure"],
            "optional_indicators": ["ATR"],
            "winrate": "TBD",
            "rr": "1R–2R",
            "risk_note": "Review manually before enabling.",
            "entry_checklist": ["Context", "Trigger", "Risk", "Invalidation"],
        })
        message = "Blank strategy created. Open Edit to refine it."
    elif action == "add_indicator":
        next_id = len(store.state["indicators"]) + 1
        store.state["indicators"].append({
            "code": f"CUSTOM_IND_{next_id}",
            "name": f"Custom Indicator {next_id}",
            "enabled": False,
            "role": "Custom",
            "classification": "Optional",
            "function": "Indicator lokal baru untuk eksperimen.",
            "params": "default",
            "used_by": [],
            "usage_success_label": "Agg. WR",
        })
        message = "Blank indicator created. Open Edit to refine it."
    elif action == "inspect_indicator" and entity_id:
        indicator = find_item(store.get()["indicators"], "code", entity_id)
        message = f"{indicator['code']} mandatory di {indicator.get('mandatory_for_count', 0)} strategy · optional di {indicator.get('optional_for_count', 0)} · live WR {indicator.get('live_usage_success', '—')}."
    elif action == "open_analytics":
        state = store.get()
        message = f"Analytics ready: {state['performance']['win_rate']} win rate · PF {state['performance']['profit_factor']} · expectancy {state['performance']['expectancy_r']}."
    elif action == "compare_strategy" and entity_id:
        strategy = find_item(store.get()["strategies"], "code", entity_id)
        message = f"{strategy['code']} compare baseline: RR {strategy['rr']} with est. WR {strategy['winrate']} and realized WR {strategy['realized_winrate']}."
    elif action == "inspect_performance" and entity_id:
        strategy = find_item(store.get()["strategies"], "code", entity_id)
        message = f"Performance card opened for {strategy['name']} · wins {strategy['wins']} / losses {strategy['losses']} / BE {strategy['break_even']}."
    elif action == "replay_trade" and entity_id:
        message = f"Replay seed prepared for {entity_id}. Use the journal button to tag the outcome."
    elif action == "tag_journal" and entity_id:
        current = store.state["journal_tags"].get(entity_id, 0) + 1
        store.state["journal_tags"][entity_id] = current
        message = f"Journal tag count for {entity_id}: {current}."
    elif action == "share_report":
        message = "Local report share bundle prepared (copy/export flow)."
    else:
        message = f"Action {action} recorded."

    store.add_log(message)
    return {"ok": True, "message": message, "state": store.commit()}


@app.put("/api/trades/filter")
def update_trade_filter(payload: TradeFilterUpdate):
    store.state["filters"] = {"trade_result": payload.result, "trade_strategy": payload.strategy}
    store.add_log(f"Trade filter updated: result={payload.result}, strategy={payload.strategy}.")
    return {"ok": True, "message": "Trade filter applied.", "state": store.commit()}


@app.get("/api/export/trades.csv")
def export_trades_csv():
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=["strategy", "side", "entry", "exit", "pnl", "result", "reason"])
    writer.writeheader()
    for trade in store.state["trades"]:
        writer.writerow(trade)
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=trades.csv"},
    )


@app.get("/api/runtime-summary")
def get_runtime_summary():
    state = store.commit()
    return {"ok": True, "runtime_summary": state.get("runtime_summary", {}), "state": state}


@app.get("/api/state")
def get_state():
    return JSONResponse(store.commit())
