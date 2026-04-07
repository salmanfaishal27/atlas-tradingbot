import json
from statistics import mean

import MetaTrader5 as mt5

from mt5_symbol import resolve_gold_symbol
from backtest_sniper import build_config, evaluate_sniper_from_arrays, extract_entry_plan, manage_position, _candle_to_dict


def get_symbol_name():
    if not mt5.initialize():
        raise RuntimeError(f"initialize failed: {mt5.last_error()}")
    symbol = resolve_gold_symbol(mt5)
    mt5.shutdown()
    if symbol is None:
        raise RuntimeError("No gold symbol found")
    return symbol.name


def choose_execution_mode(signal):
    scores = signal.get("scores", {})
    filters = signal.get("filters", {})
    signal_flags = signal.get("signals", {})
    confidence = (scores.get("confidence") or "low").lower()
    spread_ok = bool(filters.get("spread_ok"))
    volatility_ok = bool(filters.get("volatility_ok"))
    body_ratio = float(filters.get("body_ratio") or 0.0)
    dominant_score = max(float(scores.get("buy_score") or 0.0), float(scores.get("sell_score") or 0.0))
    breakout_active = bool(signal_flags.get("bullish_breakout") or signal_flags.get("bearish_breakout"))
    retest_active = bool(signal_flags.get("bullish_retest") or signal_flags.get("bearish_retest"))

    borderline_signal = bool(
        confidence == "low"
        or (confidence == "medium" and dominant_score <= 7)
        or (confidence == "medium" and body_ratio < 0.33 and not retest_active)
        or (confidence == "medium" and not breakout_active and not retest_active)
        or not spread_ok
        or not volatility_ok
    )
    return "conservative" if borderline_signal else "aggressive"


def extract_entry_plan_with_execution(signal, decision, entry, point, config, execution_mode):
    plan = extract_entry_plan(signal, decision, entry, point, config)
    if execution_mode == "conservative":
        plan["rr"] = {"low": 1.6, "medium": 2.0, "high": 2.4}.get(plan["confidence"], 2.0)
        if decision == "BUY":
            plan["tp"] = entry + plan["risk"] * plan["rr"]
        else:
            plan["tp"] = entry - plan["risk"] * plan["rr"]
    return plan


def run_backtest_with_execution_fallback(symbol_name, lookback_m5=500):
    config = build_config("aggressive")
    config["presetName"] = "aggressive"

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
    execution_fallback_count = 0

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
            manage_position(current_position, m5[i], point, config)
            if current_position.closed:
                trades.append(current_position)
                current_position = None

        if current_position is None and signal.get("decision") in ["BUY", "SELL"]:
            signal_count += 1
            entry = m5[i]["close"]
            execution_mode = choose_execution_mode(signal)
            if execution_mode == "conservative":
                execution_fallback_count += 1
            plan = extract_entry_plan_with_execution(signal, signal["decision"], entry, point, config, execution_mode)
            if plan["risk"] <= 0:
                continue
            volume = 0.5 if execution_mode == "conservative" else 1.0
            current_position = type("BacktestPosition", (), {})()
            current_position.direction = signal["decision"]
            current_position.entry = entry
            current_position.sl = plan["sl"]
            current_position.tp = plan["tp"]
            current_position.risk = plan["risk"]
            current_position.volume = volume
            current_position.confidence = plan["confidence"]
            current_position.opened_at = current_time
            current_position.setup_type = plan["setupType"]
            current_position.breakeven_done = False
            current_position.partial_done = False
            current_position.trailing_active = False
            current_position.closed = False
            current_position.closed_reason = None
            current_position.close_price = None
            current_position.close_time = None
            current_position.realized_r = 0.0
            current_position.execution_mode = execution_mode

    if current_position and not current_position.closed:
        final_candle = m5[-1]
        current_position.closed = True
        current_position.closed_reason = "eod"
        current_position.close_price = final_candle["close"]
        current_position.close_time = final_candle["time"]
        remaining = 1.0 - (config["PARTIAL_CLOSE_FRACTION"] if current_position.partial_done else 0.0)
        if current_position.direction == "BUY":
            current_position.realized_r += remaining * ((final_candle["close"] - current_position.entry) / current_position.risk)
        else:
            current_position.realized_r += remaining * ((current_position.entry - final_candle["close"]) / current_position.risk)
        trades.append(current_position)

    total_r = sum(t.realized_r * t.volume for t in trades)
    wins = sum(1 for t in trades if t.realized_r * t.volume > 0)
    losses = sum(1 for t in trades if t.realized_r * t.volume <= 0)
    avg_r = total_r / len(trades) if trades else 0.0

    return {
        "ok": True,
        "symbol": symbol_name,
        "signals": signal_count,
        "trades": len(trades),
        "wins": wins,
        "losses": losses,
        "win_rate": round((wins / len(trades) * 100) if trades else 0.0, 2),
        "total_r": round(total_r, 4),
        "avg_r": round(avg_r, 4),
        "execution_fallback_count": execution_fallback_count,
        "execution_fallback_rate": round((execution_fallback_count / len(trades) * 100) if trades else 0.0, 2),
    }


def compare_models(symbol_name):
    lookbacks = [300, 320, 340, 360, 380, 400, 420, 440, 460, 480]
    baseline = []
    redesigned = []

    from backtest_sniper import run_backtest

    for lookback in lookbacks:
        baseline.append(run_backtest(symbol_name, preset_name="aggressive", lookback_m5=lookback))
        redesigned.append(run_backtest_with_execution_fallback(symbol_name, lookback_m5=lookback))

    def summary(rows, key_name):
        return {
            "runs": len(rows),
            "avg_total_r": round(mean(r["total_r"] for r in rows), 4),
            "avg_win_rate": round(mean(r["win_rate"] for r in rows), 2),
            "avg_trades": round(mean(r["trades"] for r in rows), 2),
            key_name: round(mean(r.get(key_name, 0) for r in rows), 2),
        }

    return {
        "ok": True,
        "symbol": symbol_name,
        "baseline_aggressive": summary(baseline, "signals"),
        "redesigned_execution_fallback": summary(redesigned, "execution_fallback_rate"),
        "samples": {
            "baseline": baseline[:3],
            "redesigned": redesigned[:3],
        },
    }


def main():
    symbol_name = get_symbol_name()
    result = compare_models(symbol_name)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
