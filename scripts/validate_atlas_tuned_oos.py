import json
from statistics import mean

import MetaTrader5 as mt5

from mt5_symbol import resolve_gold_symbol
from backtest_sniper import run_backtest


SYMBOL_PRESET = "atlas_tuned_v1"
IN_SAMPLE = [320, 360, 400, 440, 480, 560]
OUT_OF_SAMPLE = [600, 680, 760, 840, 920, 1000, 1200]
BASELINES = ["conservative", "aggressive", "smart_aggressive"]


def get_symbol_name():
    if not mt5.initialize():
        raise RuntimeError(f"initialize failed: {mt5.last_error()}")
    symbol = resolve_gold_symbol(mt5)
    mt5.shutdown()
    if symbol is None:
        raise RuntimeError("No gold symbol found")
    return symbol.name


def summarize(name, rows):
    if not rows:
        return {"preset": name, "runs": 0}
    total_r_values = [r["total_r"] for r in rows]
    win_rate_values = [r["win_rate"] for r in rows]
    trade_values = [r["trades"] for r in rows]
    return {
        "preset": name,
        "runs": len(rows),
        "avg_total_r": round(mean(total_r_values), 4),
        "avg_win_rate": round(mean(win_rate_values), 2),
        "avg_trades": round(mean(trade_values), 2),
        "positive_runs": sum(1 for v in total_r_values if v > 0),
        "best_total_r": round(max(total_r_values), 4),
        "worst_total_r": round(min(total_r_values), 4),
        "samples": rows,
    }


def collect(symbol_name, preset, lookbacks):
    rows = []
    for lookback in lookbacks:
        result = run_backtest(symbol_name, preset_name=preset, lookback_m5=lookback)
        rows.append({
            "lookback": lookback,
            "total_r": result["total_r"],
            "win_rate": result["win_rate"],
            "trades": result["trades"],
            "signals": result["signals"],
            "wins": result["wins"],
            "losses": result["losses"],
        })
    return rows


def main():
    symbol_name = get_symbol_name()

    in_sample_rows = collect(symbol_name, SYMBOL_PRESET, IN_SAMPLE)
    out_sample_rows = collect(symbol_name, SYMBOL_PRESET, OUT_OF_SAMPLE)

    baselines = {}
    for preset in BASELINES:
        baselines[preset] = summarize(preset, collect(symbol_name, preset, OUT_OF_SAMPLE))

    payload = {
        "ok": True,
        "symbol": symbol_name,
        "preset": SYMBOL_PRESET,
        "in_sample": summarize(SYMBOL_PRESET, in_sample_rows),
        "out_of_sample": summarize(SYMBOL_PRESET, out_sample_rows),
        "baseline_out_of_sample": baselines,
    }
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
