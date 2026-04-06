import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen

import MetaTrader5 as mt5
from mt5_symbol import resolve_gold_symbol
from sniper_logic import evaluate_sniper

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
STATE_PATH = os.path.join(DATA_DIR, "bot-state.json")
STATUS_PATH = os.path.join(DATA_DIR, "worker-status.json")
LOG_PATH = os.path.join(DATA_DIR, "bot-log.json")
TRADE_STATE_PATH = os.path.join(DATA_DIR, "trade-state.json")
NEWS_CACHE_PATH = os.path.join(DATA_DIR, "news-cache.json")
POLL_SECONDS = 5
MAX_OPEN_POSITIONS = 3
LOT_SIZE = 0.01
RR_MULTIPLIER = 2.2
MAGIC = 20260404
BREAKEVEN_R_MULTIPLIER = 1.0
PARTIAL_R_MULTIPLIER = 1.5
PARTIAL_CLOSE_FRACTION = 0.5
TRAILING_START_R = 1.8
TRAILING_DISTANCE_R = 0.8
MAX_HOLD_BARS_DEFAULT = 999
EXIT_ON_MOMENTUM_LOSS_DEFAULT = False
NEWS_BLOCK_BEFORE_MIN = 10
NEWS_BLOCK_AFTER_MIN = 10
NEWS_SOFT_WARN_BEFORE_MIN = 30
NEWS_SOFT_WARN_AFTER_MIN = 15
NEWS_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
AUTO_ULTRA_OVERLAP_START_UTC = 12
AUTO_ULTRA_OVERLAP_END_UTC = 16


def ensure_files():
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(STATE_PATH):
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump({"running": False, "mode": "demo-live", "strategyMode": "atlas_tuned_v1", "fallbackStrategyMode": "conservative", "updatedAt": now_iso()}, f, indent=2)
    if not os.path.exists(LOG_PATH):
        with open(LOG_PATH, "w", encoding="utf-8") as f:
            json.dump([], f)
    if not os.path.exists(TRADE_STATE_PATH):
        with open(TRADE_STATE_PATH, "w", encoding="utf-8") as f:
            json.dump({"lastTradeCandleTime": None, "managedPositions": {}}, f, indent=2)
    if not os.path.exists(NEWS_CACHE_PATH):
        with open(NEWS_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump({"updatedAt": None, "events": []}, f, indent=2)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, payload):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


def append_log(event_type, message, extra=None):
    logs = read_json(LOG_PATH, [])
    logs.append({
        "time": now_iso(),
        "type": event_type,
        "message": message,
        "extra": extra or {},
    })
    logs = logs[-300:]
    write_json(LOG_PATH, logs)


def write_status(status, message, extra=None):
    payload = {
        "ok": True,
        "status": status,
        "message": message,
        "updatedAt": now_iso(),
        "extra": extra or {},
        "pid": os.getpid(),
    }
    write_json(STATUS_PATH, payload)


def count_open_positions(mt5_client, symbol_name):
    positions = mt5_client.positions_get(symbol=symbol_name) or []
    return len(positions), positions


def _normalize_volume(symbol_info, requested_volume):
    step = float(getattr(symbol_info, "volume_step", 0.01) or 0.01)
    volume_min = float(getattr(symbol_info, "volume_min", 0.01) or 0.01)
    volume_max = float(getattr(symbol_info, "volume_max", requested_volume) or requested_volume)
    normalized = round(requested_volume / step) * step
    normalized = max(volume_min, min(volume_max, normalized))
    return round(normalized, 2)


def _extract_entry_plan(signal, decision, entry, point, execution_mode="aggressive"):
    levels = signal.get("levels", {}) if isinstance(signal, dict) else {}
    scores = signal.get("scores", {}) if isinstance(signal, dict) else {}
    confidence = scores.get("confidence", "low")
    atr_proxy = float(levels.get("atr_proxy") or 0.0)
    last_high = float(levels.get("last_high") or 0.0)
    last_low = float(levels.get("last_low") or 0.0)
    breakout_high = float(levels.get("breakout_high") or last_high)
    breakout_low = float(levels.get("breakout_low") or last_low)
    recent_low = float(levels.get("recent_sweep_low") or last_low)
    recent_high = float(levels.get("recent_sweep_high") or last_high)
    retest_tolerance = float(levels.get("retest_tolerance") or atr_proxy * 0.18)
    signal_flags = signal.get("signals", {}) if isinstance(signal, dict) else {}

    strategy_mode = signal.get("signalMode") or execution_meta.get("executionMode") or "atlas_aggressive_live"
    fast_mode = strategy_mode in {"flash_scalp", "atlas_aggressive_live"}
    flash_mode = strategy_mode == "flash_scalp"
    confidence_rr = {"low": 1.0, "medium": 1.3, "high": 1.6} if flash_mode else ({"low": 1.3, "medium": 1.7, "high": 2.1} if strategy_mode == "atlas_aggressive_live" else {"low": 1.8, "medium": 2.2, "high": 2.8})
    conservative_rr = {"low": 1.6, "medium": 2.0, "high": 2.4}
    rr_map = conservative_rr if execution_mode == "conservative" and not fast_mode else confidence_rr
    rr = rr_map.get(confidence, RR_MULTIPLIER)

    if decision == "BUY":
        if signal_flags.get("bullish_rejection"):
            sl = min(last_low, recent_low) - max(atr_proxy * 0.12, point * 350)
            setup_type = "rejection"
        elif signal_flags.get("bullish_retest"):
            sl = breakout_high - max(retest_tolerance, atr_proxy * 0.1, point * 280)
            setup_type = "retest"
        else:
            sl = breakout_low - max(atr_proxy * 0.15, point * 350)
            setup_type = "breakout"
        risk = entry - sl
        tp = entry + risk * rr
    else:
        if signal_flags.get("bearish_rejection"):
            sl = max(last_high, recent_high) + max(atr_proxy * 0.12, point * 350)
            setup_type = "rejection"
        elif signal_flags.get("bearish_retest"):
            sl = breakout_low + max(retest_tolerance, atr_proxy * 0.1, point * 280)
            setup_type = "retest"
        else:
            sl = breakout_high + max(atr_proxy * 0.15, point * 350)
            setup_type = "breakout"
        risk = sl - entry
        tp = entry - risk * rr

    return {
        "setupType": setup_type,
        "confidence": confidence,
        "rr": rr,
        "sl": float(sl),
        "tp": float(tp),
        "risk": float(risk),
        "atr": atr_proxy,
        "maxHoldBars": 2 if flash_mode else (4 if strategy_mode == "atlas_aggressive_live" else MAX_HOLD_BARS_DEFAULT),
        "exitOnMomentumLoss": fast_mode,
        "breakevenR": 0.5 if flash_mode else (0.8 if strategy_mode == "atlas_aggressive_live" else BREAKEVEN_R_MULTIPLIER),
        "partialR": 0.8 if flash_mode else (1.1 if strategy_mode == "atlas_aggressive_live" else PARTIAL_R_MULTIPLIER),
        "trailingStartR": 0.9 if flash_mode else (1.2 if strategy_mode == "atlas_aggressive_live" else TRAILING_START_R),
        "trailingDistanceR": 0.35 if flash_mode else (0.5 if strategy_mode == "atlas_aggressive_live" else TRAILING_DISTANCE_R),
        "partialCloseFraction": 0.6 if flash_mode else (0.5 if strategy_mode == "atlas_aggressive_live" else PARTIAL_CLOSE_FRACTION),
    }


def _fetch_news_events():
    cache = read_json(NEWS_CACHE_PATH, {"updatedAt": None, "events": []})
    try:
        if cache.get("updatedAt"):
            updated_at = datetime.fromisoformat(cache["updatedAt"])
            if datetime.now(timezone.utc) - updated_at < timedelta(minutes=15):
                return cache.get("events", [])
    except Exception:
        pass

    try:
        req = Request(NEWS_URL, headers={"User-Agent": "ATLAS/1.0"})
        with urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        events = []
        for item in payload if isinstance(payload, list) else []:
            currency = str(item.get("currency") or "").upper()
            impact = str(item.get("impact") or item.get("impact_title") or "").lower()
            title = str(item.get("title") or item.get("event") or "")
            date_str = item.get("date") or item.get("datetime") or item.get("time")
            if currency != "USD":
                continue
            if "high" not in impact:
                continue
            try:
                event_time = datetime.fromisoformat(str(date_str).replace("Z", "+00:00"))
            except Exception:
                continue
            events.append({
                "currency": currency,
                "impact": impact,
                "title": title,
                "time": event_time.astimezone(timezone.utc).isoformat(),
            })
        write_json(NEWS_CACHE_PATH, {"updatedAt": now_iso(), "events": events})
        return events
    except Exception as exc:
        append_log("warning", "News fetch failed, using cache if available", {"error": str(exc)})
        return cache.get("events", [])


def _get_news_state():
    now = datetime.now(timezone.utc)
    events = _fetch_news_events()
    nearest = None
    state = {
        "hardBlock": False,
        "softWarning": False,
        "reason": None,
        "event": None,
    }

    for event in events:
        try:
            event_time = datetime.fromisoformat(event["time"])
        except Exception:
            continue
        minutes_to_event = (event_time - now).total_seconds() / 60
        abs_minutes = abs(minutes_to_event)
        if nearest is None or abs_minutes < nearest[0]:
            nearest = (abs_minutes, minutes_to_event, event)

    if nearest is None:
        return state

    _, minutes_to_event, event = nearest
    title = event.get("title") or "High-impact USD news"
    if -NEWS_BLOCK_AFTER_MIN <= minutes_to_event <= NEWS_BLOCK_BEFORE_MIN:
        state["hardBlock"] = True
        state["reason"] = f"News lock active: {title}"
        state["event"] = event
    elif -NEWS_SOFT_WARN_AFTER_MIN <= minutes_to_event <= NEWS_SOFT_WARN_BEFORE_MIN:
        state["softWarning"] = True
        state["reason"] = f"News caution: {title}"
        state["event"] = event

    return state


def _resolve_strategy_modes(state_snapshot):
    strategy_mode = state_snapshot.get("strategyMode") or "atlas_aggressive_live"
    fallback_strategy_mode = state_snapshot.get("fallbackStrategyMode") or "conservative"
    auto_ultra_overlap = bool(state_snapshot.get("autoUltraOverlap", True))

    now_utc = datetime.now(timezone.utc)
    in_overlap = AUTO_ULTRA_OVERLAP_START_UTC <= now_utc.hour < AUTO_ULTRA_OVERLAP_END_UTC
    active_strategy_mode = strategy_mode
    auto_reason = None

    if auto_ultra_overlap and in_overlap and strategy_mode == "atlas_aggressive_live":
        active_strategy_mode = "flash_scalp"
        auto_reason = "Auto-switched to flash_scalp during London-NY overlap"

    return {
        "primary": strategy_mode,
        "active": active_strategy_mode,
        "fallback": fallback_strategy_mode,
        "autoUltraOverlap": auto_ultra_overlap,
        "inOverlap": in_overlap,
        "autoReason": auto_reason,
    }


def place_market_order(mt5_client, symbol_name, decision, signal, symbol_info):
    tick = mt5_client.symbol_info_tick(symbol_name)
    if tick is None:
        return {"ok": False, "error": "Tick unavailable for order placement"}

    point = float(getattr(symbol_info, "point", 0.001) or 0.001)
    entry = float(tick.ask) if decision == "BUY" else float(tick.bid)
    execution_meta = signal.get("execution", {}) if isinstance(signal, dict) else {}
    execution_mode = execution_meta.get("executionMode") or "aggressive"
    entry_plan = _extract_entry_plan(signal, decision, entry, point, execution_mode=execution_mode)

    if entry_plan["risk"] <= 0:
        return {"ok": False, "error": "Invalid dynamic SL/TP calculation"}

    requested_volume = LOT_SIZE * (0.5 if execution_mode == "conservative" else 1.0)
    volume = _normalize_volume(symbol_info, requested_volume)
    order_type = mt5_client.ORDER_TYPE_BUY if decision == "BUY" else mt5_client.ORDER_TYPE_SELL

    request = {
        "action": mt5_client.TRADE_ACTION_DEAL,
        "symbol": symbol_name,
        "volume": volume,
        "type": order_type,
        "price": entry,
        "sl": entry_plan["sl"],
        "tp": entry_plan["tp"],
        "deviation": 30,
        "magic": MAGIC,
        "comment": f"ATLAS {decision} sniper {execution_mode} {entry_plan['setupType']}",
        "type_time": mt5_client.ORDER_TIME_GTC,
        "type_filling": mt5_client.ORDER_FILLING_IOC,
    }

    result = mt5_client.order_send(request)
    if result is None:
        return {"ok": False, "error": "order_send returned None"}

    payload = result._asdict()
    return {
        "ok": payload.get("retcode") == mt5_client.TRADE_RETCODE_DONE,
        "result": payload,
        "request": request,
        "plan": entry_plan,
    }


def _modify_position_sl_tp(mt5_client, position, sl=None, tp=None):
    request = {
        "action": mt5_client.TRADE_ACTION_SLTP,
        "symbol": position.symbol,
        "position": position.ticket,
        "sl": float(sl if sl is not None else position.sl),
        "tp": float(tp if tp is not None else position.tp),
        "magic": MAGIC,
        "comment": "ATLAS manage SLTP",
    }
    result = mt5_client.order_send(request)
    if result is None:
        return {"ok": False, "error": "SLTP modification returned None"}
    payload = result._asdict()
    return {"ok": payload.get("retcode") == mt5_client.TRADE_RETCODE_DONE, "result": payload}


def _close_position(mt5_client, position, reason="manual_exit"):
    tick = mt5_client.symbol_info_tick(position.symbol)
    if tick is None:
        return {"ok": False, "error": "Tick unavailable for close"}

    request = {
        "action": mt5_client.TRADE_ACTION_DEAL,
        "symbol": position.symbol,
        "volume": float(position.volume),
        "type": mt5_client.ORDER_TYPE_SELL if position.type == mt5_client.POSITION_TYPE_BUY else mt5_client.ORDER_TYPE_BUY,
        "position": position.ticket,
        "price": float(tick.bid if position.type == mt5_client.POSITION_TYPE_BUY else tick.ask),
        "deviation": 30,
        "magic": MAGIC,
        "comment": f"ATLAS {reason}",
        "type_time": mt5_client.ORDER_TIME_GTC,
        "type_filling": mt5_client.ORDER_FILLING_IOC,
    }

    result = mt5_client.order_send(request)
    if result is None:
        return {"ok": False, "error": "Close order_send returned None"}
    payload = result._asdict()
    return {"ok": payload.get("retcode") == mt5_client.TRADE_RETCODE_DONE, "result": payload}


def _partial_close_position(mt5_client, position, symbol_info, close_fraction=PARTIAL_CLOSE_FRACTION):
    tick = mt5_client.symbol_info_tick(position.symbol)
    if tick is None:
        return {"ok": False, "error": "Tick unavailable for partial close"}

    close_volume = _normalize_volume(symbol_info, float(position.volume) * close_fraction)
    if close_volume >= float(position.volume):
        volume_min = float(getattr(symbol_info, "volume_min", 0.01) or 0.01)
        close_volume = max(volume_min, round(float(position.volume) - volume_min, 2))

    if close_volume <= 0 or close_volume >= float(position.volume):
        return {"ok": False, "error": "Partial close volume invalid"}

    request = {
        "action": mt5_client.TRADE_ACTION_DEAL,
        "symbol": position.symbol,
        "volume": close_volume,
        "type": mt5_client.ORDER_TYPE_SELL if position.type == mt5_client.POSITION_TYPE_BUY else mt5_client.ORDER_TYPE_BUY,
        "position": position.ticket,
        "price": float(tick.bid if position.type == mt5_client.POSITION_TYPE_BUY else tick.ask),
        "deviation": 30,
        "magic": MAGIC,
        "comment": "ATLAS partial scalp",
        "type_time": mt5_client.ORDER_TIME_GTC,
        "type_filling": mt5_client.ORDER_FILLING_IOC,
    }

    result = mt5_client.order_send(request)
    if result is None:
        return {"ok": False, "error": "Partial close order_send returned None"}
    payload = result._asdict()
    return {"ok": payload.get("retcode") == mt5_client.TRADE_RETCODE_DONE, "result": payload, "closedVolume": close_volume}


def _build_position_key(position):
    return str(getattr(position, "ticket", None) or getattr(position, "identifier", None) or "")


def manage_open_positions(mt5_client, positions, trade_state, symbol_info_by_name):
    managed_positions = trade_state.get("managedPositions", {}) if isinstance(trade_state.get("managedPositions"), dict) else {}
    management_events = []

    active_keys = {_build_position_key(p) for p in positions if _build_position_key(p)}
    managed_positions = {k: v for k, v in managed_positions.items() if k in active_keys}

    for position in positions:
        position_key = _build_position_key(position)
        if not position_key:
            continue
        symbol_info = symbol_info_by_name.get(position.symbol)
        if symbol_info is None:
            continue

        point = float(getattr(symbol_info, "point", 0.001) or 0.001)
        current = mt5_client.symbol_info_tick(position.symbol)
        if current is None:
            continue

        state = managed_positions.get(position_key, {
            "breakevenDone": False,
            "partialDone": False,
            "trailingActive": False,
            "initialVolume": float(position.volume),
            "direction": "BUY" if position.type == mt5_client.POSITION_TYPE_BUY else "SELL",
            "openedAt": now_iso(),
            "openedBarTime": None,
            "maxHoldBars": MAX_HOLD_BARS_DEFAULT,
            "exitOnMomentumLoss": EXIT_ON_MOMENTUM_LOSS_DEFAULT,
            "breakevenR": BREAKEVEN_R_MULTIPLIER,
            "partialR": PARTIAL_R_MULTIPLIER,
            "trailingStartR": TRAILING_START_R,
            "trailingDistanceR": TRAILING_DISTANCE_R,
            "partialCloseFraction": PARTIAL_CLOSE_FRACTION,
        })

        entry_price = float(position.price_open)
        sl = float(position.sl or 0.0)
        tp = float(position.tp or 0.0)

        if not state.get("openedBarTime"):
            state["openedBarTime"] = int(getattr(position, "time", 0) or 0)

        if position.type == mt5_client.POSITION_TYPE_BUY:
            current_price = float(current.bid)
            risk = max(entry_price - sl, point)
            profit_distance = current_price - entry_price
            breakeven_sl = entry_price + point * 80
            trailing_sl = current_price - risk * float(state.get("trailingDistanceR", TRAILING_DISTANCE_R))
            better_trailing = trailing_sl > sl + point * 30
        else:
            current_price = float(current.ask)
            risk = max(sl - entry_price, point)
            profit_distance = entry_price - current_price
            breakeven_sl = entry_price - point * 80
            trailing_sl = current_price + risk * float(state.get("trailingDistanceR", TRAILING_DISTANCE_R))
            better_trailing = trailing_sl < sl - point * 30

        hold_minutes = max(0.0, (time.time() - float(getattr(position, "time", time.time()) or time.time())) / 60.0)
        max_hold_bars = int(state.get("maxHoldBars", MAX_HOLD_BARS_DEFAULT) or MAX_HOLD_BARS_DEFAULT)
        max_hold_minutes = 10 if max_hold_bars <= 2 else (20 if max_hold_bars <= 4 else None)
        if max_hold_minutes is not None and hold_minutes >= max_hold_minutes:
            close_result = _close_position(mt5_client, position, reason="time_exit")
            if close_result.get("ok"):
                management_events.append({
                    "ticket": position.ticket,
                    "action": "time_exit",
                    "result": close_result,
                })
                append_log("manage", f"Time exit executed for ticket {position.ticket}", close_result)
                managed_positions.pop(position_key, None)
                continue

        momentum_exit_enabled = bool(state.get("exitOnMomentumLoss", False))
        tick_open = float(getattr(position, "price_open", entry_price))
        if momentum_exit_enabled and profit_distance < risk * 0.3:
            if position.type == mt5_client.POSITION_TYPE_BUY and current_price <= tick_open + point * 20:
                close_result = _close_position(mt5_client, position, reason="momentum_exit")
                if close_result.get("ok"):
                    management_events.append({
                        "ticket": position.ticket,
                        "action": "momentum_exit",
                        "result": close_result,
                    })
                    append_log("manage", f"Momentum exit executed for ticket {position.ticket}", close_result)
                    managed_positions.pop(position_key, None)
                    continue
            elif position.type != mt5_client.POSITION_TYPE_BUY and current_price >= tick_open - point * 20:
                close_result = _close_position(mt5_client, position, reason="momentum_exit")
                if close_result.get("ok"):
                    management_events.append({
                        "ticket": position.ticket,
                        "action": "momentum_exit",
                        "result": close_result,
                    })
                    append_log("manage", f"Momentum exit executed for ticket {position.ticket}", close_result)
                    managed_positions.pop(position_key, None)
                    continue

        if not state.get("breakevenDone") and profit_distance >= risk * float(state.get("breakevenR", BREAKEVEN_R_MULTIPLIER)):
            modify_result = _modify_position_sl_tp(mt5_client, position, sl=breakeven_sl, tp=tp)
            if modify_result.get("ok"):
                state["breakevenDone"] = True
                management_events.append({
                    "ticket": position.ticket,
                    "action": "breakeven",
                    "result": modify_result,
                })
                append_log("manage", f"Moved ticket {position.ticket} to breakeven", modify_result)
                sl = breakeven_sl

        if not state.get("partialDone") and profit_distance >= risk * float(state.get("partialR", PARTIAL_R_MULTIPLIER)):
            partial_result = _partial_close_position(mt5_client, position, symbol_info, close_fraction=float(state.get("partialCloseFraction", PARTIAL_CLOSE_FRACTION)))
            if partial_result.get("ok"):
                state["partialDone"] = True
                management_events.append({
                    "ticket": position.ticket,
                    "action": "partial_close",
                    "result": partial_result,
                })
                append_log("manage", f"Partial close executed for ticket {position.ticket}", partial_result)

        if profit_distance >= risk * float(state.get("trailingStartR", TRAILING_START_R)) and better_trailing:
            trail_result = _modify_position_sl_tp(mt5_client, position, sl=trailing_sl, tp=tp)
            if trail_result.get("ok"):
                state["trailingActive"] = True
                management_events.append({
                    "ticket": position.ticket,
                    "action": "trailing_stop",
                    "result": trail_result,
                })
                append_log("manage", f"Trailing stop updated for ticket {position.ticket}", trail_result)

        managed_positions[position_key] = state

    trade_state["managedPositions"] = managed_positions
    return trade_state, management_events


def fetch_mt5_snapshot_and_signal_and_maybe_trade():
    if not mt5.initialize():
        return {"connected": False, "error": f"initialize failed: {mt5.last_error()}"}

    terminal = mt5.terminal_info()
    account = mt5.account_info()
    resolved_symbol = resolve_gold_symbol(mt5)
    symbol_name = resolved_symbol.name if resolved_symbol else "XAUUSD"
    symbol = mt5.symbol_info_tick(symbol_name)
    symbol_info = mt5.symbol_info(symbol_name)

    if terminal is None or account is None:
        error = mt5.last_error()
        mt5.shutdown()
        return {"connected": False, "error": f"terminal/account unavailable: {error}"}

    state_snapshot = read_json(STATE_PATH, {"strategyMode": "atlas_aggressive_live", "fallbackStrategyMode": "conservative", "autoUltraOverlap": True})
    strategy_modes = _resolve_strategy_modes(state_snapshot)
    strategy_mode = strategy_modes["active"]
    fallback_strategy_mode = strategy_modes["fallback"]
    signal = evaluate_sniper(mt5, symbol_name, mode=strategy_mode, fallback_mode=fallback_strategy_mode)
    news_state = _get_news_state()
    open_count, positions = count_open_positions(mt5, symbol_name)
    trade_state = read_json(TRADE_STATE_PATH, {"lastTradeCandleTime": None, "managedPositions": {}})
    symbol_info_by_name = {symbol_name: symbol_info} if symbol_info is not None else {}
    trade_state, management_events = manage_open_positions(mt5, positions, trade_state, symbol_info_by_name)
    trade_result = None
    trade_block_reason = None

    if not signal or not signal.get("ok"):
        signal = signal or {"ok": False, "error": "Signal evaluation failed"}
        trade_block_reason = signal.get("error", "Signal evaluation failed")

    signal.setdefault("protection", {})
    signal["protection"]["news"] = news_state

    execution_info = signal.get("execution", {}) if isinstance(signal, dict) else {}
    if execution_info.get("fallbackUsed"):
        append_log("strategy", f"Conservative execution fallback used", {
            "signalMode": signal.get("signalMode"),
            "executionMode": execution_info.get("executionMode"),
            "fallbackExecutionMode": execution_info.get("fallbackExecutionMode"),
            "decision": signal.get("decision"),
            "reason": execution_info.get("reason"),
        })

    decision = signal.get("decision", "NO_TRADE")
    levels = signal.get("levels", {}) if isinstance(signal, dict) else {}
    scores = signal.get("scores", {}) if isinstance(signal, dict) else {}
    filters = signal.get("filters", {}) if isinstance(signal, dict) else {}
    candle_marker = levels.get("last_candle_time") or levels.get("last_close")

    min_score_to_trade = int(filters.get("min_score_to_trade", 0) or 0)
    buy_score = int(scores.get("buy_score", 0) or 0)
    sell_score = int(scores.get("sell_score", 0) or 0)
    near_entry_score = max(buy_score, sell_score)
    near_entry_key = f"nearEntry:{candle_marker}:{strategy_mode}:{near_entry_score}"

    if not terminal.trade_allowed:
        trade_block_reason = trade_block_reason or "Trading not allowed in terminal"
    elif open_count >= MAX_OPEN_POSITIONS:
        trade_block_reason = trade_block_reason or f"Max open positions reached ({MAX_OPEN_POSITIONS})"
    elif news_state.get("hardBlock"):
        trade_block_reason = trade_block_reason or news_state.get("reason") or "High-impact news lock"
    elif decision not in ["BUY", "SELL"]:
        trade_block_reason = trade_block_reason or "No valid sniper signal"
    elif trade_state.get("lastTradeCandleTime") == candle_marker:
        trade_block_reason = trade_block_reason or "Trade already placed on this candle"
    elif symbol_info is None:
        trade_block_reason = trade_block_reason or "Symbol info unavailable"
    else:
        trade_result = place_market_order(mt5, symbol_name, decision, signal, symbol_info)
        if trade_result.get("ok"):
            trade_state["lastTradeCandleTime"] = candle_marker
            order_payload = trade_result.get("result") or {}
            order_id = order_payload.get("order") or order_payload.get("deal")
            if order_id:
                managed_positions = trade_state.get("managedPositions", {}) if isinstance(trade_state.get("managedPositions"), dict) else {}
                managed_positions[str(order_id)] = {
                    "breakevenDone": False,
                    "partialDone": False,
                    "trailingActive": False,
                    "initialVolume": float(trade_result.get("request", {}).get("volume") or LOT_SIZE),
                    "direction": decision,
                    "openedAt": now_iso(),
                    "openedBarTime": int(symbol.time or 0) if symbol is not None else None,
                    "maxHoldBars": int(trade_result.get("plan", {}).get("maxHoldBars", MAX_HOLD_BARS_DEFAULT)),
                    "exitOnMomentumLoss": bool(trade_result.get("plan", {}).get("exitOnMomentumLoss", False)),
                    "breakevenR": float(trade_result.get("plan", {}).get("breakevenR", BREAKEVEN_R_MULTIPLIER)),
                    "partialR": float(trade_result.get("plan", {}).get("partialR", PARTIAL_R_MULTIPLIER)),
                    "trailingStartR": float(trade_result.get("plan", {}).get("trailingStartR", TRAILING_START_R)),
                    "trailingDistanceR": float(trade_result.get("plan", {}).get("trailingDistanceR", TRAILING_DISTANCE_R)),
                    "partialCloseFraction": float(trade_result.get("plan", {}).get("partialCloseFraction", PARTIAL_CLOSE_FRACTION)),
                    "signalMode": signal.get("signalMode"),
                }
                trade_state["managedPositions"] = managed_positions
            append_log("trade", f"Executed {decision} demo order", trade_result)
        else:
            trade_block_reason = trade_result.get("error") or str(trade_result.get("result"))

    recent_events = trade_state.get("recentEvents", {}) if isinstance(trade_state.get("recentEvents"), dict) else {}
    recent_events = {k: v for k, v in recent_events.items() if isinstance(v, str)}
    if decision == "NO_TRADE" and 2 <= near_entry_score <= 4 and near_entry_score < min_score_to_trade and near_entry_key not in recent_events:
        append_log("near_entry", f"Near entry detected: score {near_entry_score}/{min_score_to_trade}", {
            "strategyMode": strategy_mode,
            "buyScore": buy_score,
            "sellScore": sell_score,
            "threshold": min_score_to_trade,
            "bias": signal.get("bias"),
            "reason": signal.get("reason"),
            "candle": candle_marker,
        })
        recent_events[near_entry_key] = now_iso()
    trade_state["recentEvents"] = dict(list(recent_events.items())[-80:])

    write_json(TRADE_STATE_PATH, trade_state)

    snapshot = {
        "connected": True,
        "account": {
            "login": account.login,
            "server": account.server,
            "balance": account.balance,
            "equity": account.equity,
            "currency": account.currency,
        },
        "terminal": {
            "trade_allowed": terminal.trade_allowed,
            "tradeapi_disabled": terminal.tradeapi_disabled,
            "connected": terminal.connected,
        },
        "symbol": {
            "name": symbol_name,
            "bid": getattr(symbol, "bid", None),
            "ask": getattr(symbol, "ask", None),
            "time": getattr(symbol, "time", None),
            "visible": resolved_symbol.visible if resolved_symbol else None,
            "point": resolved_symbol.point if resolved_symbol else None,
            "volume_min": resolved_symbol.volume_min if resolved_symbol else None,
        },
        "positions": {
            "openCount": open_count,
            "tickets": [getattr(p, "ticket", None) for p in positions],
            "managed": trade_state.get("managedPositions", {}),
        },
        "sniper": signal,
        "strategyConfig": {
            "primary": strategy_modes["primary"],
            "fallback": fallback_strategy_mode,
            "fallbackUsed": bool(execution_info.get("fallbackUsed")),
            "activeMode": execution_info.get("executionMode") if execution_info.get("used") else strategy_mode,
            "signalMode": signal.get("signalMode") if isinstance(signal, dict) else strategy_mode,
            "executionMode": execution_info.get("executionMode") if execution_info.get("used") else strategy_mode,
            "autoUltraOverlap": strategy_modes["autoUltraOverlap"],
            "inOverlap": strategy_modes["inOverlap"],
            "autoReason": strategy_modes["autoReason"],
        },
        "trade": {
            "attempted": decision in ["BUY", "SELL"] and trade_block_reason is None,
            "blockReason": trade_block_reason,
            "result": trade_result,
            "managementEvents": management_events,
        },
    }
    mt5.shutdown()
    return snapshot


def main():
    ensure_files()
    append_log("system", "Bot worker started")
    write_status("starting", "Bot worker initialized")

    while True:
        state = read_json(STATE_PATH, {"running": False})
        if not state.get("running"):
            write_status("stopped", "Bot state is OFF. Worker exiting.")
            append_log("system", "Bot worker stopped by state file")
            break

        snapshot = fetch_mt5_snapshot_and_signal_and_maybe_trade()
        if snapshot.get("connected"):
            sniper = snapshot.get("sniper", {}) if isinstance(snapshot.get("sniper"), dict) else {}
            decision = sniper.get("decision", "NO_TRADE")
            trade = snapshot.get("trade", {}) if isinstance(snapshot.get("trade"), dict) else {}
            trade_result_payload = trade.get("result") if isinstance(trade.get("result"), dict) else None
            management_events = trade.get("managementEvents") if isinstance(trade.get("managementEvents"), list) else []
            if trade_result_payload and trade_result_payload.get("ok"):
                message = f"Auto-trade executed: {decision}"
            elif management_events:
                message = f"Position managed: {management_events[0].get('action', 'update')}"
            else:
                message = f"Sniper decision: {decision}"
            write_status("running", message, snapshot)
            append_log("signal", message, snapshot)
        else:
            write_status("warning", "MT5 connection issue", snapshot)
            append_log("warning", "MT5 connection issue", snapshot)

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        write_status("stopped", "Bot worker interrupted")
        append_log("system", "Bot worker interrupted")
        sys.exit(0)
    except Exception as exc:
        write_status("error", f"Bot worker crashed: {exc}")
        append_log("error", "Bot worker crashed", {"error": str(exc)})
        sys.exit(1)
