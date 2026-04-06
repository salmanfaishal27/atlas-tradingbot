import json
from itertools import product
from statistics import mean

import MetaTrader5 as mt5

from mt5_symbol import resolve_gold_symbol
import backtest_sniper
from backtest_sniper import BASE_CONFIG, PRESETS, run_backtest


GRID = {
    "MIN_SCORE_TO_TRADE": [6, 7],
    "MAX_SPREAD_POINTS": [400, 420, 440],
    "MIN_BODY_TO_RANGE": [0.30, 0.34, 0.38],
    "M1_CONFIRM_BREAK_BUFFER": [-0.01, 0.0, 0.03],
    "ALLOW_LOW_CONFIDENCE": [False],
}

LOOKBACKS = [320, 360, 400, 440, 480, 560]
TOP_N = 12
PRESET_PREFIX = "grid"


def get_symbol_name():
    if not mt5.initialize():
        raise RuntimeError(f"initialize failed: {mt5.last_error()}")
    symbol = resolve_gold_symbol(mt5)
    mt5.shutdown()
    if symbol is None:
        raise RuntimeError("No gold symbol found")
    return symbol.name


def register_grid_variants():
    keys = list(GRID.keys())
    variants = []
    for idx, values in enumerate(product(*(GRID[k] for k in keys)), start=1):
        patch = dict(zip(keys, values))
        name = f"{PRESET_PREFIX}_{idx:03d}"
        PRESETS[name] = patch
        variants.append((name, patch))
    return variants


def score_variant(rows):
    avg_total_r = mean(r["total_r"] for r in rows)
    avg_win_rate = mean(r["win_rate"] for r in rows)
    avg_trades = mean(r["trades"] for r in rows)
    positive_runs = sum(1 for r in rows if r["total_r"] > 0)
    worst_total_r = min(r["total_r"] for r in rows)
    best_total_r = max(r["total_r"] for r in rows)
    stability = positive_runs / len(rows)
    composite = (
        avg_total_r * 100
        + stability * 10
        + (avg_win_rate / 100.0)
        + min(avg_trades, 5) * 0.2
        + best_total_r * 2
        + worst_total_r
    )
    return {
        "runs": len(rows),
        "avg_total_r": round(avg_total_r, 4),
        "avg_win_rate": round(avg_win_rate, 2),
        "avg_trades": round(avg_trades, 2),
        "positive_runs": positive_runs,
        "best_total_r": round(best_total_r, 4),
        "worst_total_r": round(worst_total_r, 4),
        "stability": round(stability, 2),
        "composite": round(composite, 4),
    }


def main():
    symbol_name = get_symbol_name()
    variants = register_grid_variants()
    ranked = []

    for name, patch in variants:
        rows = []
        for lookback in LOOKBACKS:
            result = run_backtest(symbol_name, preset_name=name, lookback_m5=lookback)
            rows.append({
                "lookback": lookback,
                "total_r": result["total_r"],
                "win_rate": result["win_rate"],
                "trades": result["trades"],
                "signals": result["signals"],
            })

        summary = score_variant(rows)
        ranked.append({
            "preset": name,
            "patch": patch,
            **summary,
            "samples": rows,
        })

    ranked.sort(key=lambda x: (x["composite"], x["avg_total_r"], x["stability"], x["avg_win_rate"]), reverse=True)

    payload = {
        "ok": True,
        "symbol": symbol_name,
        "grid_size": len(variants),
        "lookbacks": LOOKBACKS,
        "top": ranked[:TOP_N],
        "best": ranked[0] if ranked else None,
        "baseline_presets": list(backtest_sniper.PRESETS.keys())[:8],
    }
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
