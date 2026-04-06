import json
from dataclasses import dataclass, asdict
from statistics import mean
from datetime import datetime, timezone

import MetaTrader5 as mt5

from mt5_symbol import resolve_gold_symbol

BASE_CONFIG = {
    "SCALP_SESSION_START_UTC": 6,
    "SCALP_SESSION_END_UTC": 20,
    "MAX_SPREAD_POINTS": 420,
    "MIN_ATR_POINTS": 1800,
    "MAX_ATR_POINTS": 16000,
    "MIN_BODY_TO_RANGE": 0.35,
    "LOOKBACK_SWEEP_BARS": 6,
    "BREAKOUT_LOOKBACK_BARS": 12,
    "RETEST_TOLERANCE_ATR": 0.18,
    "MIN_SCORE_TO_TRADE": 7,
    "RR_BY_CONFIDENCE": {"low": 1.8, "medium": 2.2, "high": 2.8},
    "BREAKEVEN_R_MULTIPLIER": 1.0,
    "PARTIAL_R_MULTIPLIER": 1.5,
    "PARTIAL_CLOSE_FRACTION": 0.5,
    "TRAILING_START_R": 1.8,
    "TRAILING_DISTANCE_R": 0.8,
    "MAX_HOLD_BARS": 999,
    "EXIT_ON_MOMENTUM_LOSS": False,
    "DEFAULT_SPREAD_POINTS": 380,
    "M1_CONFIRM_BREAK_BUFFER": 0.0,
    "ALLOW_LOW_CONFIDENCE": True,
    "OVERLAP_START_UTC": 12,
    "OVERLAP_END_UTC": 16,
    "SMART_OVERLAP_SCORE": 6,
    "SMART_HIGH_CONFIDENCE_SCORE": 6,
    "SMART_RETEST_SCORE": 6,
    "SMART_BREAKOUT_BONUS": 0,
    "SMART_RETEST_BONUS": 0,
    "SMART_REJECTION_PENALTY": 0,
    "SMART_REQUIRE_TREND_ALIGNMENT": False,
    "SMART_ONLY_IN_OVERLAP": False,
    "SMART_WEAK_SPREAD_PENALTY": 0,
    "SMART_WEAK_VOL_PENALTY": 0,
    "SMART_CONTINUATION_BONUS": 0,
}

PRESETS = {
    "conservative": {
        "MIN_SCORE_TO_TRADE": 7,
        "MAX_SPREAD_POINTS": 380,
        "MIN_BODY_TO_RANGE": 0.4,
        "DEFAULT_SPREAD_POINTS": 360,
        "M1_CONFIRM_BREAK_BUFFER": 0.05,
        "ALLOW_LOW_CONFIDENCE": False,
    },
    "balanced": {
        "MIN_SCORE_TO_TRADE": 6,
        "MAX_SPREAD_POINTS": 420,
        "MIN_BODY_TO_RANGE": 0.35,
        "DEFAULT_SPREAD_POINTS": 380,
        "M1_CONFIRM_BREAK_BUFFER": 0.0,
        "ALLOW_LOW_CONFIDENCE": True,
    },
    "aggressive": {
        "MIN_SCORE_TO_TRADE": 6,
        "MAX_SPREAD_POINTS": 430,
        "MIN_BODY_TO_RANGE": 0.3,
        "DEFAULT_SPREAD_POINTS": 385,
        "M1_CONFIRM_BREAK_BUFFER": -0.01,
        "TRAILING_START_R": 1.9,
        "ALLOW_LOW_CONFIDENCE": False,
    },
    "smart_aggressive": {
        "MIN_SCORE_TO_TRADE": 6,
        "MAX_SPREAD_POINTS": 440,
        "MIN_BODY_TO_RANGE": 0.3,
        "DEFAULT_SPREAD_POINTS": 385,
        "M1_CONFIRM_BREAK_BUFFER": -0.015,
        "ALLOW_LOW_CONFIDENCE": False,
        "SMART_OVERLAP_SCORE": 5,
        "SMART_HIGH_CONFIDENCE_SCORE": 5,
        "SMART_RETEST_SCORE": 5,
        "SMART_BREAKOUT_BONUS": 1,
        "SMART_RETEST_BONUS": 1,
        "SMART_REJECTION_PENALTY": 0,
        "SMART_REQUIRE_TREND_ALIGNMENT": False,
        "SMART_ONLY_IN_OVERLAP": False,
        "SMART_WEAK_SPREAD_PENALTY": 1,
        "SMART_WEAK_VOL_PENALTY": 1,
        "SMART_CONTINUATION_BONUS": 1,
    },
    "atlas_tuned_v1": {
        "MIN_SCORE_TO_TRADE": 7,
        "MAX_SPREAD_POINTS": 400,
        "MIN_BODY_TO_RANGE": 0.3,
        "DEFAULT_SPREAD_POINTS": 380,
        "M1_CONFIRM_BREAK_BUFFER": 0.03,
        "ALLOW_LOW_CONFIDENCE": False,
    },
    "atlas_aggressive_live": {
        "MIN_SCORE_TO_TRADE": 5,
        "MAX_SPREAD_POINTS": 450,
        "MIN_ATR_POINTS": 1700,
        "MAX_ATR_POINTS": 18000,
        "MIN_BODY_TO_RANGE": 0.25,
        "LOOKBACK_SWEEP_BARS": 5,
        "BREAKOUT_LOOKBACK_BARS": 10,
        "RETEST_TOLERANCE_ATR": 0.22,
        "DEFAULT_SPREAD_POINTS": 390,
        "M1_CONFIRM_BREAK_BUFFER": -0.018,
        "ALLOW_LOW_CONFIDENCE": False,
        "RR_BY_CONFIDENCE": {"low": 1.3, "medium": 1.7, "high": 2.1},
        "BREAKEVEN_R_MULTIPLIER": 0.8,
        "PARTIAL_R_MULTIPLIER": 1.1,
        "PARTIAL_CLOSE_FRACTION": 0.5,
        "TRAILING_START_R": 1.2,
        "TRAILING_DISTANCE_R": 0.5,
        "MAX_HOLD_BARS": 4,
        "EXIT_ON_MOMENTUM_LOSS": True,
    },
    "ultra_aggressive": {
        "MIN_SCORE_TO_TRADE": 5,
        "MAX_SPREAD_POINTS": 480,
        "MIN_BODY_TO_RANGE": 0.24,
        "DEFAULT_SPREAD_POINTS": 395,
        "M1_CONFIRM_BREAK_BUFFER": -0.025,
        "ALLOW_LOW_CONFIDENCE": True,
        "TRAILING_START_R": 1.7,
    },
    "flash_scalp": {
        "SCALP_SESSION_START_UTC": 12,
        "SCALP_SESSION_END_UTC": 16,
        "MIN_SCORE_TO_TRADE": 5,
        "MAX_SPREAD_POINTS": 430,
        "MIN_ATR_POINTS": 1500,
        "MAX_ATR_POINTS": 20000,
        "MIN_BODY_TO_RANGE": 0.28,
        "LOOKBACK_SWEEP_BARS": 4,
        "BREAKOUT_LOOKBACK_BARS": 8,
        "RETEST_TOLERANCE_ATR": 0.22,
        "DEFAULT_SPREAD_POINTS": 390,
        "M1_CONFIRM_BREAK_BUFFER": -0.01,
        "ALLOW_LOW_CONFIDENCE": False,
        "RR_BY_CONFIDENCE": {"low": 1.0, "medium": 1.3, "high": 1.6},
        "BREAKEVEN_R_MULTIPLIER": 0.5,
        "PARTIAL_R_MULTIPLIER": 0.8,
        "PARTIAL_CLOSE_FRACTION": 0.6,
        "TRAILING_START_R": 0.9,
        "TRAILING_DISTANCE_R": 0.35,
        "MAX_HOLD_BARS": 2,
        "EXIT_ON_MOMENTUM_LOSS": True,
    },
}


@dataclass
class Position:
    direction: str
    entry: float
    sl: float
    tp: float
    risk: float
    volume: float
    confidence: str
    opened_at: int
    setup_type: str
    opened_index: int = 0
    breakeven_done: bool = False
    partial_done: bool = False
    trailing_active: bool = False
    closed: bool = False
    closed_reason: str | None = None
    close_price: float | None = None
    close_time: int | None = None
    realized_r: float = 0.0


def build_config(preset_name: str):
    config = dict(BASE_CONFIG)
    config.update(PRESETS.get(preset_name, {}))
    return config


def ema(values, period):
    if len(values) < period:
        return None
    k = 2 / (period + 1)
    ema_value = values[0]
    for value in values[1:]:
        ema_value = value * k + ema_value * (1 - k)
    return ema_value


def _candle_to_dict(row):
    return {
        "time": int(row[0]),
        "open": float(row[1]),
        "high": float(row[2]),
        "low": float(row[3]),
        "close": float(row[4]),
    }


def _body(candle):
    return abs(candle["close"] - candle["open"])


def _range(candle):
    return max(candle["high"] - candle["low"], 0.000001)


def _upper_wick(candle):
    return candle["high"] - max(candle["open"], candle["close"])


def _lower_wick(candle):
    return min(candle["open"], candle["close"]) - candle["low"]


def _in_scalp_session(timestamp_value, config):
    dt = datetime.fromtimestamp(int(timestamp_value), tz=timezone.utc)
    return config["SCALP_SESSION_START_UTC"] <= dt.hour < config["SCALP_SESSION_END_UTC"], dt


def _in_overlap_session(dt, config):
    return config["OVERLAP_START_UTC"] <= dt.hour < config["OVERLAP_END_UTC"]


def _close_to_level(price, level, tolerance):
    return abs(price - level) <= tolerance


def _score_to_confidence(score):
    if score >= 9:
        return "high"
    if score >= 7:
        return "medium"
    return "low"


def _effective_threshold(config, session_dt, confidence, setup_type, in_overlap):
    threshold = config["MIN_SCORE_TO_TRADE"]
    if config.get("presetName") == "smart_aggressive":
        if in_overlap and setup_type == "breakout":
            threshold = min(threshold, config.get("SMART_OVERLAP_SCORE", threshold))
        if setup_type == "retest":
            threshold = min(threshold, config.get("SMART_RETEST_SCORE", threshold))
        if confidence == "high":
            threshold = min(threshold, config.get("SMART_HIGH_CONFIDENCE_SCORE", threshold))
    return threshold


def evaluate_sniper_from_arrays(m1, m5, m15, point, config, spread_points=None):
    spread_points = config["DEFAULT_SPREAD_POINTS"] if spread_points is None else spread_points
    if len(m1) < 80 or len(m5) < 50 or len(m15) < 40:
        return {"ok": False, "error": "Not enough market data"}

    m1_closes = [r["close"] for r in m1]
    m5_closes = [r["close"] for r in m5]
    m15_closes = [r["close"] for r in m15]

    fast_ema_m5 = ema(m5_closes[-50:], 9)
    slow_ema_m5 = ema(m5_closes[-50:], 21)
    fast_ema_m15 = ema(m15_closes[-40:], 9)
    slow_ema_m15 = ema(m15_closes[-40:], 21)

    last_closed = m5[-2]
    prev_closed = m5[-3]
    recent_window = m5[-(config["LOOKBACK_SWEEP_BARS"] + 2):-2]
    breakout_window = m5[-(config["BREAKOUT_LOOKBACK_BARS"] + 2):-2]
    m1_last = m1[-2]
    m1_prev = m1[-3]

    recent_low = min(r["low"] for r in recent_window)
    recent_high = max(r["high"] for r in recent_window)
    breakout_high = max(r["high"] for r in breakout_window)
    breakout_low = min(r["low"] for r in breakout_window)

    m5_atr = mean([r["high"] - r["low"] for r in m5[-15:]])
    atr_points = float(m5_atr / point)
    retest_tolerance = m5_atr * config["RETEST_TOLERANCE_ATR"]

    body_ratio = _body(last_closed) / _range(last_closed)
    bullish_rejection = bool(
        last_closed["low"] < recent_low
        and last_closed["close"] > recent_low
        and last_closed["close"] > last_closed["open"]
        and _lower_wick(last_closed) > _body(last_closed)
    )
    bearish_rejection = bool(
        last_closed["high"] > recent_high
        and last_closed["close"] < recent_high
        and last_closed["close"] < last_closed["open"]
        and _upper_wick(last_closed) > _body(last_closed)
    )

    bullish_breakout = bool(
        last_closed["close"] > breakout_high
        and prev_closed["close"] <= breakout_high
        and body_ratio >= config["MIN_BODY_TO_RANGE"]
    )
    bearish_breakout = bool(
        last_closed["close"] < breakout_low
        and prev_closed["close"] >= breakout_low
        and body_ratio >= config["MIN_BODY_TO_RANGE"]
    )

    bullish_retest = bool(
        prev_closed["close"] > breakout_high
        and _close_to_level(last_closed["low"], breakout_high, retest_tolerance)
        and last_closed["close"] > breakout_high
        and last_closed["close"] > last_closed["open"]
    )
    bearish_retest = bool(
        prev_closed["close"] < breakout_low
        and _close_to_level(last_closed["high"], breakout_low, retest_tolerance)
        and last_closed["close"] < breakout_low
        and last_closed["close"] < last_closed["open"]
    )

    bullish_bias = bool(
        fast_ema_m15 is not None and slow_ema_m15 is not None and fast_ema_m15 > slow_ema_m15
        and fast_ema_m5 is not None and slow_ema_m5 is not None and fast_ema_m5 >= slow_ema_m5
        and last_closed["close"] >= fast_ema_m5
    )
    bearish_bias = bool(
        fast_ema_m15 is not None and slow_ema_m15 is not None and fast_ema_m15 < slow_ema_m15
        and fast_ema_m5 is not None and slow_ema_m5 is not None and fast_ema_m5 <= slow_ema_m5
        and last_closed["close"] <= fast_ema_m5
    )

    trend_aligned_buy = bullish_bias and (bullish_breakout or bullish_retest)
    trend_aligned_sell = bearish_bias and (bearish_breakout or bearish_retest)

    bullish_break_level = m1_prev["high"] + point * config["M1_CONFIRM_BREAK_BUFFER"]
    bearish_break_level = m1_prev["low"] - point * config["M1_CONFIRM_BREAK_BUFFER"]
    m1_bullish_confirm = bool(m1_last["close"] > m1_last["open"] and m1_last["close"] > bullish_break_level)
    m1_bearish_confirm = bool(m1_last["close"] < m1_last["open"] and m1_last["close"] < bearish_break_level)
    continuation_up = bool(prev_closed["close"] > prev_closed["open"] and last_closed["close"] > prev_closed["high"])
    continuation_down = bool(prev_closed["close"] < prev_closed["open"] and last_closed["close"] < prev_closed["low"])

    in_session, session_dt = _in_scalp_session(last_closed["time"], config)
    in_overlap = _in_overlap_session(session_dt, config)
    spread_ok = spread_points <= config["MAX_SPREAD_POINTS"]
    volatility_ok = config["MIN_ATR_POINTS"] <= atr_points <= config["MAX_ATR_POINTS"]

    buy_score = 0
    sell_score = 0
    if bullish_bias:
        buy_score += 2
    if bearish_bias:
        sell_score += 2
    if bullish_rejection:
        buy_score += 3
    if bearish_rejection:
        sell_score += 3
    if bullish_breakout:
        buy_score += 3
    if bearish_breakout:
        sell_score += 3
    if bullish_retest:
        buy_score += 2
    if bearish_retest:
        sell_score += 2
    if m1_bullish_confirm:
        buy_score += 2
    if m1_bearish_confirm:
        sell_score += 2
    if continuation_up:
        buy_score += 1
    if continuation_down:
        sell_score += 1
    if body_ratio >= 0.5:
        if bullish_bias:
            buy_score += 1
        if bearish_bias:
            sell_score += 1
    if not in_session:
        buy_score -= 3
        sell_score -= 3
    if not spread_ok:
        buy_score -= 2
        sell_score -= 2
    if not volatility_ok:
        buy_score -= 2
        sell_score -= 2

    if config.get("presetName") == "smart_aggressive":
        if bullish_breakout:
            buy_score += config.get("SMART_BREAKOUT_BONUS", 0)
        if bearish_breakout:
            sell_score += config.get("SMART_BREAKOUT_BONUS", 0)
        if bullish_retest:
            buy_score += config.get("SMART_RETEST_BONUS", 0)
        if bearish_retest:
            sell_score += config.get("SMART_RETEST_BONUS", 0)
        if continuation_up and m1_bullish_confirm:
            buy_score += config.get("SMART_CONTINUATION_BONUS", 0)
        if continuation_down and m1_bearish_confirm:
            sell_score += config.get("SMART_CONTINUATION_BONUS", 0)
        if bullish_rejection:
            buy_score -= config.get("SMART_REJECTION_PENALTY", 0)
        if bearish_rejection:
            sell_score -= config.get("SMART_REJECTION_PENALTY", 0)
        if not spread_ok:
            buy_score -= config.get("SMART_WEAK_SPREAD_PENALTY", 0)
            sell_score -= config.get("SMART_WEAK_SPREAD_PENALTY", 0)
        if not volatility_ok:
            buy_score -= config.get("SMART_WEAK_VOL_PENALTY", 0)
            sell_score -= config.get("SMART_WEAK_VOL_PENALTY", 0)

    best_confidence = _score_to_confidence(max(buy_score, sell_score))
    buy_setup_type = "retest" if bullish_retest else "breakout" if bullish_breakout else "rejection" if bullish_rejection else "none"
    sell_setup_type = "retest" if bearish_retest else "breakout" if bearish_breakout else "rejection" if bearish_rejection else "none"
    buy_threshold = _effective_threshold(config, session_dt, best_confidence, buy_setup_type, in_overlap)
    sell_threshold = _effective_threshold(config, session_dt, best_confidence, sell_setup_type, in_overlap)

    buy_signal = buy_score >= buy_threshold and buy_score > sell_score
    sell_signal = sell_score >= sell_threshold and sell_score > buy_score

    if not config.get("ALLOW_LOW_CONFIDENCE", True):
        if buy_signal and _score_to_confidence(buy_score) == "low":
            buy_signal = False
        if sell_signal and _score_to_confidence(sell_score) == "low":
            sell_signal = False

    return {
        "ok": True,
        "strategy": f"Sniper {config.get('presetName', 'custom')}",
        "bias": "bullish" if bullish_bias else "bearish" if bearish_bias else "neutral",
        "session": {
            "utc_hour": session_dt.hour,
            "in_scalp_session": in_session,
            "in_overlap": in_overlap,
        },
        "filters": {
            "spread_ok": spread_ok,
            "volatility_ok": volatility_ok,
            "atr_points": atr_points,
            "body_ratio": body_ratio,
            "min_score_to_trade": config["MIN_SCORE_TO_TRADE"],
            "effective_buy_threshold": buy_threshold,
            "effective_sell_threshold": sell_threshold,
        },
        "signals": {
            "buy": buy_signal,
            "sell": sell_signal,
            "bullish_rejection": bullish_rejection,
            "bearish_rejection": bearish_rejection,
            "bullish_breakout": bullish_breakout,
            "bearish_breakout": bearish_breakout,
            "bullish_retest": bullish_retest,
            "bearish_retest": bearish_retest,
            "m1_bullish_confirm": m1_bullish_confirm,
            "m1_bearish_confirm": m1_bearish_confirm,
            "continuation_up": continuation_up,
            "continuation_down": continuation_down,
            "bullish_bias": bullish_bias,
            "bearish_bias": bearish_bias,
            "trend_aligned_buy": trend_aligned_buy,
            "trend_aligned_sell": trend_aligned_sell,
        },
        "scores": {
            "buy_score": buy_score,
            "sell_score": sell_score,
            "confidence": best_confidence,
        },
        "levels": {
            "recent_sweep_low": float(recent_low),
            "recent_sweep_high": float(recent_high),
            "breakout_high": float(breakout_high),
            "breakout_low": float(breakout_low),
            "last_open": float(last_closed["open"]),
            "last_high": float(last_closed["high"]),
            "last_low": float(last_closed["low"]),
            "last_close": float(last_closed["close"]),
            "prev_close": float(prev_closed["close"]),
            "atr_proxy": float(m5_atr),
            "point": point,
            "retest_tolerance": float(retest_tolerance),
            "last_candle_time": int(last_closed["time"]),
        },
        "decision": "BUY" if buy_signal else "SELL" if sell_signal else "NO_TRADE",
    }


def extract_entry_plan(signal, decision, entry, point, config):
    levels = signal.get("levels", {})
    scores = signal.get("scores", {})
    confidence = scores.get("confidence", "low")
    atr_proxy = float(levels.get("atr_proxy") or 0.0)
    last_high = float(levels.get("last_high") or 0.0)
    last_low = float(levels.get("last_low") or 0.0)
    breakout_high = float(levels.get("breakout_high") or last_high)
    breakout_low = float(levels.get("breakout_low") or last_low)
    recent_low = float(levels.get("recent_sweep_low") or last_low)
    recent_high = float(levels.get("recent_sweep_high") or last_high)
    retest_tolerance = float(levels.get("retest_tolerance") or atr_proxy * config["RETEST_TOLERANCE_ATR"])
    signal_flags = signal.get("signals", {})
    rr = config["RR_BY_CONFIDENCE"].get(confidence, 2.2)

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

    return {"setupType": setup_type, "confidence": confidence, "rr": rr, "sl": sl, "tp": tp, "risk": risk}


def manage_position(position, candle, point, config, current_index=None):
    if position.closed:
        return []

    events = []
    if current_index is not None and (current_index - position.opened_index) >= int(config.get("MAX_HOLD_BARS", 999)):
        remaining = 1.0 - (config["PARTIAL_CLOSE_FRACTION"] if position.partial_done else 0.0)
        if position.direction == "BUY":
            position.realized_r += remaining * ((candle["close"] - position.entry) / position.risk)
        else:
            position.realized_r += remaining * ((position.entry - candle["close"]) / position.risk)
        position.closed = True
        position.closed_reason = "time_exit"
        position.close_price = candle["close"]
        position.close_time = candle["time"]
        return ["time_exit"]

    if position.direction == "BUY":
        high = candle["high"]
        low = candle["low"]
        profit_distance = high - position.entry

        if not position.breakeven_done and profit_distance >= position.risk * config["BREAKEVEN_R_MULTIPLIER"]:
            position.sl = max(position.sl, position.entry + point * 80)
            position.breakeven_done = True
            events.append("breakeven")

        if not position.partial_done and profit_distance >= position.risk * config["PARTIAL_R_MULTIPLIER"]:
            position.realized_r += config["PARTIAL_CLOSE_FRACTION"] * config["PARTIAL_R_MULTIPLIER"]
            position.partial_done = True
            events.append("partial_close")

        if profit_distance >= position.risk * config["TRAILING_START_R"]:
            trailing_sl = high - position.risk * config["TRAILING_DISTANCE_R"]
            if trailing_sl > position.sl + point * 30:
                position.sl = trailing_sl
                position.trailing_active = True
                events.append("trailing_stop")

        if config.get("EXIT_ON_MOMENTUM_LOSS") and candle["close"] < candle["open"] and profit_distance < position.risk * 0.3:
            remaining = 1.0 - (config["PARTIAL_CLOSE_FRACTION"] if position.partial_done else 0.0)
            position.realized_r += remaining * ((candle["close"] - position.entry) / position.risk)
            position.closed = True
            position.closed_reason = "momentum_exit"
            position.close_price = candle["close"]
            position.close_time = candle["time"]
        elif low <= position.sl:
            remaining = 1.0 - (config["PARTIAL_CLOSE_FRACTION"] if position.partial_done else 0.0)
            position.realized_r += remaining * ((position.sl - position.entry) / position.risk)
            position.closed = True
            position.closed_reason = "sl"
            position.close_price = position.sl
            position.close_time = candle["time"]
        elif high >= position.tp:
            remaining = 1.0 - (config["PARTIAL_CLOSE_FRACTION"] if position.partial_done else 0.0)
            position.realized_r += remaining * ((position.tp - position.entry) / position.risk)
            position.closed = True
            position.closed_reason = "tp"
            position.close_price = position.tp
            position.close_time = candle["time"]
    else:
        high = candle["high"]
        low = candle["low"]
        profit_distance = position.entry - low

        if not position.breakeven_done and profit_distance >= position.risk * config["BREAKEVEN_R_MULTIPLIER"]:
            position.sl = min(position.sl, position.entry - point * 80)
            position.breakeven_done = True
            events.append("breakeven")

        if not position.partial_done and profit_distance >= position.risk * config["PARTIAL_R_MULTIPLIER"]:
            position.realized_r += config["PARTIAL_CLOSE_FRACTION"] * config["PARTIAL_R_MULTIPLIER"]
            position.partial_done = True
            events.append("partial_close")

        if profit_distance >= position.risk * config["TRAILING_START_R"]:
            trailing_sl = low + position.risk * config["TRAILING_DISTANCE_R"]
            if trailing_sl < position.sl - point * 30:
                position.sl = trailing_sl
                position.trailing_active = True
                events.append("trailing_stop")

        if config.get("EXIT_ON_MOMENTUM_LOSS") and candle["close"] > candle["open"] and profit_distance < position.risk * 0.3:
            remaining = 1.0 - (config["PARTIAL_CLOSE_FRACTION"] if position.partial_done else 0.0)
            position.realized_r += remaining * ((position.entry - candle["close"]) / position.risk)
            position.closed = True
            position.closed_reason = "momentum_exit"
            position.close_price = candle["close"]
            position.close_time = candle["time"]
        elif high >= position.sl:
            remaining = 1.0 - (config["PARTIAL_CLOSE_FRACTION"] if position.partial_done else 0.0)
            position.realized_r += remaining * ((position.entry - position.sl) / position.risk)
            position.closed = True
            position.closed_reason = "sl"
            position.close_price = position.sl
            position.close_time = candle["time"]
        elif low <= position.tp:
            remaining = 1.0 - (config["PARTIAL_CLOSE_FRACTION"] if position.partial_done else 0.0)
            position.realized_r += remaining * ((position.entry - position.tp) / position.risk)
            position.closed = True
            position.closed_reason = "tp"
            position.close_price = position.tp
            position.close_time = candle["time"]

    return events


def run_backtest(symbol_name, preset_name="balanced", lookback_m5=500):
    config = build_config(preset_name)
    config["presetName"] = preset_name

    if not mt5.initialize():
        raise RuntimeError(f"initialize failed: {mt5.last_error()}")

    symbol = mt5.symbol_info(symbol_name)
    if symbol is None:
        mt5.shutdown()
        raise RuntimeError(f"Symbol info unavailable for {symbol_name}")

    point = float(getattr(symbol, "point", 0.001) or 0.001)
    rates_m1 = mt5.copy_rates_from_pos(symbol_name, mt5.TIMEFRAME_M1, 0, max(lookback_m5 * 5 + 300, 1200))
    rates_m5 = mt5.copy_rates_from_pos(symbol_name, mt5.TIMEFRAME_M5, 0, lookback_m5 + 300)
    rates_m15 = mt5.copy_rates_from_pos(symbol_name, mt5.TIMEFRAME_M15, 0, max(lookback_m5 // 3 + 200, 400))
    mt5.shutdown()

    if rates_m1 is None or rates_m5 is None or rates_m15 is None:
        raise RuntimeError("Historical rates unavailable")

    m1 = [_candle_to_dict(r) for r in list(rates_m1)]
    m5 = [_candle_to_dict(r) for r in list(rates_m5)]
    m15 = [_candle_to_dict(r) for r in list(rates_m15)]

    trades = []
    current_position = None
    signal_count = 0

    for i in range(120, len(m5) - 1):
        current_time = m5[i]["time"]
        m5_slice = m5[: i + 1]
        m1_slice = [c for c in m1 if c["time"] <= current_time]
        m15_slice = [c for c in m15 if c["time"] <= current_time]

        if len(m1_slice) < 80 or len(m15_slice) < 40:
            continue

        signal = evaluate_sniper_from_arrays(m1_slice, m5_slice, m15_slice, point, config)
        if not signal.get("ok"):
            continue

        if current_position and not current_position.closed:
            manage_position(current_position, m5[i], point, config, current_index=i)
            if current_position.closed:
                trades.append(asdict(current_position))
                current_position = None

        if current_position is None and signal.get("decision") in ["BUY", "SELL"]:
            signal_count += 1
            entry = m5[i]["close"]
            plan = extract_entry_plan(signal, signal["decision"], entry, point, config)
            if plan["risk"] <= 0:
                continue
            current_position = Position(
                direction=signal["decision"],
                entry=entry,
                sl=plan["sl"],
                tp=plan["tp"],
                risk=plan["risk"],
                volume=1.0,
                confidence=plan["confidence"],
                opened_at=current_time,
                setup_type=plan["setupType"],
                opened_index=i,
            )

    if current_position and not current_position.closed:
        final_candle = m5[-1]
        current_position.closed = True
        current_position.closed_reason = "eod"
        current_position.close_price = final_candle["close"]
        current_position.close_time = final_candle["time"]
        if current_position.direction == "BUY":
            current_position.realized_r += (1.0 - (config["PARTIAL_CLOSE_FRACTION"] if current_position.partial_done else 0.0)) * ((final_candle["close"] - current_position.entry) / current_position.risk)
        else:
            current_position.realized_r += (1.0 - (config["PARTIAL_CLOSE_FRACTION"] if current_position.partial_done else 0.0)) * ((current_position.entry - final_candle["close"]) / current_position.risk)
        trades.append(asdict(current_position))

    total_r = sum(t["realized_r"] for t in trades)
    wins = sum(1 for t in trades if t["realized_r"] > 0)
    losses = sum(1 for t in trades if t["realized_r"] <= 0)
    avg_r = total_r / len(trades) if trades else 0.0

    return {
        "ok": True,
        "preset": preset_name,
        "symbol": symbol_name,
        "signals": signal_count,
        "trades": len(trades),
        "wins": wins,
        "losses": losses,
        "win_rate": round((wins / len(trades) * 100) if trades else 0.0, 2),
        "total_r": round(total_r, 4),
        "avg_r": round(avg_r, 4),
        "recent_trades": trades[-5:],
    }


def compare_presets(symbol_name):
    results = [run_backtest(symbol_name, preset_name=name) for name in PRESETS.keys()]
    best_by_total_r = max(results, key=lambda x: x["total_r"], default=None)
    best_by_win_rate = max(results, key=lambda x: x["win_rate"], default=None)
    return {
        "ok": True,
        "symbol": symbol_name,
        "results": results,
        "best_total_r": best_by_total_r["preset"] if best_by_total_r else None,
        "best_win_rate": best_by_win_rate["preset"] if best_by_win_rate else None,
    }


def main():
    if not mt5.initialize():
        print(json.dumps({"ok": False, "error": f"initialize failed: {mt5.last_error()}"}))
        return
    symbol = resolve_gold_symbol(mt5)
    mt5.shutdown()
    if symbol is None:
        print(json.dumps({"ok": False, "error": "No gold symbol found"}))
        return

    result = compare_presets(symbol.name)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
