from statistics import mean
from datetime import datetime, timezone


PRESETS = {
    "conservative": {
        "scalp_session_start_utc": 6,
        "scalp_session_end_utc": 20,
        "max_spread_points": 380,
        "min_atr_points": 1800,
        "max_atr_points": 16000,
        "min_body_to_range": 0.40,
        "lookback_sweep_bars": 6,
        "breakout_lookback_bars": 12,
        "retest_tolerance_atr": 0.18,
        "min_score_to_trade": 7,
        "m1_confirm_break_buffer_points": 50,
        "allow_low_confidence": False,
        "continuation_bonus": 1,
        "breakout_bonus": 0,
        "retest_bonus": 0,
        "rejection_penalty": 0,
    },
    "aggressive": {
        "scalp_session_start_utc": 6,
        "scalp_session_end_utc": 20,
        "max_spread_points": 430,
        "min_atr_points": 1800,
        "max_atr_points": 16000,
        "min_body_to_range": 0.30,
        "lookback_sweep_bars": 6,
        "breakout_lookback_bars": 12,
        "retest_tolerance_atr": 0.18,
        "min_score_to_trade": 6,
        "m1_confirm_break_buffer_points": -10,
        "allow_low_confidence": False,
        "continuation_bonus": 1,
        "breakout_bonus": 1,
        "retest_bonus": 1,
        "rejection_penalty": 0,
    },
    "atlas_aggressive_live": {
        "scalp_session_start_utc": 6,
        "scalp_session_end_utc": 20,
        "max_spread_points": 430,
        "min_atr_points": 1800,
        "max_atr_points": 17000,
        "min_body_to_range": 0.29,
        "lookback_sweep_bars": 6,
        "breakout_lookback_bars": 11,
        "retest_tolerance_atr": 0.20,
        "min_score_to_trade": 6,
        "m1_confirm_break_buffer_points": -10,
        "allow_low_confidence": False,
        "continuation_bonus": 1,
        "breakout_bonus": 1,
        "retest_bonus": 1,
        "rejection_penalty": 0,
    },
    "ultra_aggressive": {
        "scalp_session_start_utc": 5,
        "scalp_session_end_utc": 21,
        "max_spread_points": 480,
        "min_atr_points": 1500,
        "max_atr_points": 19000,
        "min_body_to_range": 0.24,
        "lookback_sweep_bars": 5,
        "breakout_lookback_bars": 9,
        "retest_tolerance_atr": 0.24,
        "min_score_to_trade": 5,
        "m1_confirm_break_buffer_points": -25,
        "allow_low_confidence": True,
        "continuation_bonus": 2,
        "breakout_bonus": 2,
        "retest_bonus": 1,
        "rejection_penalty": 0,
    },
    "flash_scalp": {
        "scalp_session_start_utc": 12,
        "scalp_session_end_utc": 16,
        "max_spread_points": 430,
        "min_atr_points": 1500,
        "max_atr_points": 20000,
        "min_body_to_range": 0.28,
        "lookback_sweep_bars": 4,
        "breakout_lookback_bars": 8,
        "retest_tolerance_atr": 0.22,
        "min_score_to_trade": 5,
        "m1_confirm_break_buffer_points": -10,
        "allow_low_confidence": False,
        "continuation_bonus": 2,
        "breakout_bonus": 2,
        "retest_bonus": 1,
        "rejection_penalty": 0,
    },
}

DEFAULT_SIGNAL_MODE = "aggressive"
DEFAULT_EXECUTION_FALLBACK = "conservative"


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
    return config["scalp_session_start_utc"] <= dt.hour < config["scalp_session_end_utc"], dt


def _close_to_level(price, level, tolerance):
    return abs(price - level) <= tolerance


def _score_to_confidence(score):
    if score >= 9:
        return "high"
    if score >= 7:
        return "medium"
    return "low"


def _evaluate_with_preset(mt5, symbol_name, mode_name):
    config = PRESETS.get(mode_name, PRESETS[DEFAULT_SIGNAL_MODE])
    rates_m1 = mt5.copy_rates_from_pos(symbol_name, mt5.TIMEFRAME_M1, 0, 240)
    rates_m5 = mt5.copy_rates_from_pos(symbol_name, mt5.TIMEFRAME_M5, 0, 240)
    rates_m15 = mt5.copy_rates_from_pos(symbol_name, mt5.TIMEFRAME_M15, 0, 180)
    tick = mt5.symbol_info_tick(symbol_name)
    symbol_info = mt5.symbol_info(symbol_name)

    if (
        rates_m1 is None
        or rates_m5 is None
        or rates_m15 is None
        or tick is None
        or symbol_info is None
        or len(rates_m1) < 80
        or len(rates_m5) < 50
        or len(rates_m15) < 40
    ):
        return {"ok": False, "error": "Not enough market data"}

    point = float(getattr(symbol_info, "point", 0.001) or 0.001)
    spread_points = float(((getattr(tick, "ask", 0.0) or 0.0) - (getattr(tick, "bid", 0.0) or 0.0)) / point)

    m1 = [_candle_to_dict(r) for r in list(rates_m1)]
    m5 = [_candle_to_dict(r) for r in list(rates_m5)]
    m15 = [_candle_to_dict(r) for r in list(rates_m15)]

    m1_closes = [r["close"] for r in m1]
    m5_closes = [r["close"] for r in m5]
    m15_closes = [r["close"] for r in m15]

    fast_ema_m5 = ema(m5_closes[-50:], 9)
    slow_ema_m5 = ema(m5_closes[-50:], 21)
    fast_ema_m15 = ema(m15_closes[-40:], 9)
    slow_ema_m15 = ema(m15_closes[-40:], 21)

    last_closed = m5[-2]
    prev_closed = m5[-3]
    recent_window = m5[-(config["lookback_sweep_bars"] + 2):-2]
    breakout_window = m5[-(config["breakout_lookback_bars"] + 2):-2]
    m1_last = m1[-2]
    m1_prev = m1[-3]

    recent_low = min(r["low"] for r in recent_window)
    recent_high = max(r["high"] for r in recent_window)
    breakout_high = max(r["high"] for r in breakout_window)
    breakout_low = min(r["low"] for r in breakout_window)

    m5_atr = mean([r["high"] - r["low"] for r in m5[-15:]])
    atr_points = float(m5_atr / point)
    retest_tolerance = m5_atr * config["retest_tolerance_atr"]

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
        and body_ratio >= config["min_body_to_range"]
    )
    bearish_breakout = bool(
        last_closed["close"] < breakout_low
        and prev_closed["close"] >= breakout_low
        and body_ratio >= config["min_body_to_range"]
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
        fast_ema_m15 is not None
        and slow_ema_m15 is not None
        and fast_ema_m15 > slow_ema_m15
        and fast_ema_m5 is not None
        and slow_ema_m5 is not None
        and fast_ema_m5 >= slow_ema_m5
        and last_closed["close"] >= fast_ema_m5
    )
    bearish_bias = bool(
        fast_ema_m15 is not None
        and slow_ema_m15 is not None
        and fast_ema_m15 < slow_ema_m15
        and fast_ema_m5 is not None
        and slow_ema_m5 is not None
        and fast_ema_m5 <= slow_ema_m5
        and last_closed["close"] <= fast_ema_m5
    )

    bullish_break_level = m1_prev["high"] + point * config["m1_confirm_break_buffer_points"]
    bearish_break_level = m1_prev["low"] - point * config["m1_confirm_break_buffer_points"]
    m1_bullish_confirm = bool(m1_last["close"] > m1_last["open"] and m1_last["close"] > bullish_break_level)
    m1_bearish_confirm = bool(m1_last["close"] < m1_last["open"] and m1_last["close"] < bearish_break_level)

    continuation_up = bool(prev_closed["close"] > prev_closed["open"] and last_closed["close"] > prev_closed["high"])
    continuation_down = bool(prev_closed["close"] < prev_closed["open"] and last_closed["close"] < prev_closed["low"])

    in_session, session_dt = _in_scalp_session(last_closed["time"], config)
    spread_ok = spread_points <= config["max_spread_points"]
    volatility_ok = config["min_atr_points"] <= atr_points <= config["max_atr_points"]

    buy_score = 0
    sell_score = 0
    if bullish_bias:
        buy_score += 2
    if bearish_bias:
        sell_score += 2
    if bullish_rejection:
        buy_score += 3 - config["rejection_penalty"]
    if bearish_rejection:
        sell_score += 3 - config["rejection_penalty"]
    if bullish_breakout:
        buy_score += 3 + config["breakout_bonus"]
    if bearish_breakout:
        sell_score += 3 + config["breakout_bonus"]
    if bullish_retest:
        buy_score += 2 + config["retest_bonus"]
    if bearish_retest:
        sell_score += 2 + config["retest_bonus"]
    if m1_bullish_confirm:
        buy_score += 2
    if m1_bearish_confirm:
        sell_score += 2
    if continuation_up:
        buy_score += config["continuation_bonus"]
    if continuation_down:
        sell_score += config["continuation_bonus"]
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

    buy_signal = buy_score >= config["min_score_to_trade"] and buy_score > sell_score
    sell_signal = sell_score >= config["min_score_to_trade"] and sell_score > buy_score

    if not config["allow_low_confidence"]:
        if buy_signal and _score_to_confidence(buy_score) == "low":
            buy_signal = False
        if sell_signal and _score_to_confidence(sell_score) == "low":
            sell_signal = False

    blocked_by = []
    if not in_session:
        blocked_by.append("Outside London/NY scalp session")
    if not spread_ok:
        blocked_by.append("Spread too wide")
    if not volatility_ok:
        blocked_by.append("Volatility out of scalp range")
    if buy_score < config["min_score_to_trade"] and sell_score < config["min_score_to_trade"]:
        blocked_by.append("Score below trade threshold")

    if buy_signal:
        reason = f"Bullish sniper {mode_name} ready: score {buy_score}/{sell_score}, confidence {_score_to_confidence(buy_score)}"
    elif sell_signal:
        reason = f"Bearish sniper {mode_name} ready: score {sell_score}/{buy_score}, confidence {_score_to_confidence(sell_score)}"
    else:
        blockers = ", ".join(blocked_by) if blocked_by else "Directional edge not strong enough"
        reason = f"No valid sniper {mode_name} setup: {blockers}"

    return {
        "ok": True,
        "symbol": symbol_name,
        "tick": {
            "bid": float(getattr(tick, "bid", 0.0) or 0.0),
            "ask": float(getattr(tick, "ask", 0.0) or 0.0),
            "spread_points": spread_points,
        },
        "strategy": f"Sniper Scalping {mode_name}",
        "signalMode": mode_name,
        "bias": "bullish" if bullish_bias else "bearish" if bearish_bias else "neutral",
        "session": {
            "utc_hour": session_dt.hour,
            "in_scalp_session": in_session,
        },
        "filters": {
            "spread_ok": spread_ok,
            "volatility_ok": volatility_ok,
            "atr_points": atr_points,
            "body_ratio": body_ratio,
            "min_score_to_trade": config["min_score_to_trade"],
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
        },
        "scores": {
            "buy_score": buy_score,
            "sell_score": sell_score,
            "confidence": _score_to_confidence(max(buy_score, sell_score)),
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
        "reason": reason,
    }


def select_execution_profile(signal, primary_execution_mode=None, fallback_execution_mode=None):
    primary = primary_execution_mode or DEFAULT_SIGNAL_MODE
    fallback = fallback_execution_mode or DEFAULT_EXECUTION_FALLBACK

    if not signal or not signal.get("ok") or signal.get("decision") not in ["BUY", "SELL"]:
        return {
            "used": False,
            "executionMode": primary,
            "fallbackExecutionMode": fallback,
            "fallbackUsed": False,
            "reason": "No executable signal",
        }

    confidence = ((signal.get("scores") or {}).get("confidence") or "low").lower()
    filters = signal.get("filters") or {}
    scores = signal.get("scores") or {}
    signals = signal.get("signals") or {}

    spread_ok = bool(filters.get("spread_ok"))
    volatility_ok = bool(filters.get("volatility_ok"))
    body_ratio = float(filters.get("body_ratio") or 0.0)
    buy_score = float(scores.get("buy_score") or 0.0)
    sell_score = float(scores.get("sell_score") or 0.0)
    dominant_score = max(buy_score, sell_score)
    breakout_active = bool(signals.get("bullish_breakout") or signals.get("bearish_breakout"))
    retest_active = bool(signals.get("bullish_retest") or signals.get("bearish_retest"))

    borderline_signal = bool(
        confidence == "low"
        or (confidence == "medium" and dominant_score <= 7)
        or (confidence == "medium" and body_ratio < 0.33 and not retest_active)
        or (confidence == "medium" and not breakout_active and not retest_active)
        or not spread_ok
        or not volatility_ok
    )

    use_fallback = borderline_signal
    return {
        "used": True,
        "executionMode": fallback if use_fallback else primary,
        "fallbackExecutionMode": fallback,
        "fallbackUsed": use_fallback,
        "reason": "Conservative execution fallback due to borderline signal quality" if use_fallback else "Aggressive execution profile active",
    }


def evaluate_sniper(mt5, symbol_name, mode=None, fallback_mode=None):
    signal_mode = mode or DEFAULT_SIGNAL_MODE
    execution_fallback_mode = fallback_mode or DEFAULT_EXECUTION_FALLBACK

    signal = _evaluate_with_preset(mt5, symbol_name, signal_mode)
    if not signal.get("ok"):
        return signal

    execution = select_execution_profile(signal, primary_execution_mode=signal_mode, fallback_execution_mode=execution_fallback_mode)
    signal["execution"] = execution
    return signal
