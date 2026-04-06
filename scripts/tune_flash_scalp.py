import json
from itertools import product
from statistics import mean

import MetaTrader5 as mt5

from mt5_symbol import resolve_gold_symbol
from backtest_sniper import PRESETS, run_backtest

GRID = {
    "MIN_SCORE_TO_TRADE": [5],
    "MAX_SPREAD_POINTS": [420, 450],
    "MIN_BODY_TO_RANGE": [0.24, 0.28],
    "M1_CONFIRM_BREAK_BUFFER": [-0.01, 0.0],
    "ALLOW_LOW_CONFIDENCE": [False],
    "BREAKEVEN_R_MULTIPLIER": [0.5, 0.6],
    "PARTIAL_R_MULTIPLIER": [0.8, 1.0],
    "TRAILING_START_R": [0.9, 1.1],
    "TRAILING_DISTANCE_R": [0.35, 0.45],
    "RR_BY_CONFIDENCE": [
        {"low": 1.0, "medium": 1.3, "high": 1.6},
        {"low": 1.1, "medium": 1.4, "high": 1.7},
    ],
}
LOOKBACKS = [320, 440, 560, 760, 920]
TOP_N = 8
PREFIX = "flash_grid"


def get_symbol_name():
    if not mt5.initialize():
        raise RuntimeError(f"initialize failed: {mt5.last_error()}")
    symbol = resolve_gold_symbol(mt5)
    mt5.shutdown()
    if symbol is None:
        raise RuntimeError("No gold symbol found")
    return symbol.name


def register_variants():
    keys = list(GRID.keys())
    variants = []
    base = dict(PRESETS["flash_scalp"])
    for i, values in enumerate(product(*(GRID[k] for k in keys)), start=1):
        patch = dict(zip(keys, values))
        name = f"{PREFIX}_{i:03d}"
        PRESETS[name] = {**base, **patch}
        variants.append((name, patch))
    return variants


def summarize(rows):
    total_r = [r["total_r"] for r in rows]
    trades = [r["trades"] for r in rows]
    wins = [r["win_rate"] for r in rows]
    pos = sum(1 for x in total_r if x > 0)
    return {
        "avg_total_r": round(mean(total_r), 4),
        "avg_trades": round(mean(trades), 2),
        "avg_win_rate": round(mean(wins), 2),
        "positive_runs": pos,
        "best_total_r": round(max(total_r), 4),
        "worst_total_r": round(min(total_r), 4),
    }


def score(summary):
    return round(
        summary["avg_total_r"] * 100
        + summary["positive_runs"] * 10
        + min(summary["avg_trades"], 18) * 0.12
        + summary["avg_win_rate"] / 20
        + summary["worst_total_r"] * 0.5,
        4,
    )


def main():
    symbol = get_symbol_name()
    variants = register_variants()
    ranked = []

    for name, patch in variants:
        rows = []
        for lookback in LOOKBACKS:
            result = run_backtest(symbol, preset_name=name, lookback_m5=lookback)
            rows.append({
                "lookback": lookback,
                "trades": result["trades"],
                "win_rate": result["win_rate"],
                "total_r": result["total_r"],
                "signals": result["signals"],
            })
        summary = summarize(rows)
        ranked.append({
            "preset": name,
            "patch": patch,
            **summary,
            "score": score(summary),
            "samples": rows,
        })

    ranked.sort(key=lambda x: x["score"], reverse=True)
    print(json.dumps({
        "ok": True,
        "symbol": symbol,
        "tested": len(ranked),
        "top": ranked[:TOP_N],
        "best": ranked[0] if ranked else None,
    }, indent=2))


if __name__ == "__main__":
    main()
