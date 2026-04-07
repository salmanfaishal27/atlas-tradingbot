import json
from statistics import mean

import MetaTrader5 as mt5

from mt5_symbol import resolve_gold_symbol
from backtest_sniper import run_backtest, PRESETS, BASE_CONFIG


VARIANTS = {
    "conservative_plus": {
        "MIN_SCORE_TO_TRADE": 7,
        "MAX_SPREAD_POINTS": 390,
        "MIN_BODY_TO_RANGE": 0.38,
        "DEFAULT_SPREAD_POINTS": 365,
        "M1_CONFIRM_BREAK_BUFFER": 0.03,
        "ALLOW_LOW_CONFIDENCE": False,
    },
    "balanced_plus": {
        "MIN_SCORE_TO_TRADE": 6,
        "MAX_SPREAD_POINTS": 410,
        "MIN_BODY_TO_RANGE": 0.34,
        "DEFAULT_SPREAD_POINTS": 375,
        "M1_CONFIRM_BREAK_BUFFER": 0.0,
        "ALLOW_LOW_CONFIDENCE": False,
    },
    "aggressive_plus": {
        "MIN_SCORE_TO_TRADE": 6,
        "MAX_SPREAD_POINTS": 435,
        "MIN_BODY_TO_RANGE": 0.31,
        "DEFAULT_SPREAD_POINTS": 385,
        "M1_CONFIRM_BREAK_BUFFER": -0.01,
        "TRAILING_START_R": 1.9,
        "ALLOW_LOW_CONFIDENCE": False,
    },
    "smart_aggressive_plus": {
        "MIN_SCORE_TO_TRADE": 7,
        "MAX_SPREAD_POINTS": 425,
        "MIN_BODY_TO_RANGE": 0.31,
        "DEFAULT_SPREAD_POINTS": 380,
        "M1_CONFIRM_BREAK_BUFFER": -0.01,
        "SMART_OVERLAP_SCORE": 6,
        "SMART_HIGH_CONFIDENCE_SCORE": 6,
        "ALLOW_LOW_CONFIDENCE": False,
    },
}


def get_symbol_name():
    if not mt5.initialize():
        raise RuntimeError(f"initialize failed: {mt5.last_error()}")
    symbol = resolve_gold_symbol(mt5)
    mt5.shutdown()
    if symbol is None:
        raise RuntimeError("No gold symbol found")
    return symbol.name


def register_variants():
    for name, patch in VARIANTS.items():
        config = dict(BASE_CONFIG)
        config.update(patch)
        PRESETS[name] = patch


def summarize_runs(rows):
    if not rows:
        return {}
    return {
        "runs": len(rows),
        "avg_total_r": round(mean(r["total_r"] for r in rows), 4),
        "avg_win_rate": round(mean(r["win_rate"] for r in rows), 2),
        "avg_trades": round(mean(r["trades"] for r in rows), 2),
        "best_total_r": max(r["total_r"] for r in rows),
        "worst_total_r": min(r["total_r"] for r in rows),
        "positive_runs": sum(1 for r in rows if r["total_r"] > 0),
    }


def main():
    register_variants()
    symbol_name = get_symbol_name()

    preset_names = [
        "conservative",
        "conservative_plus",
        "balanced",
        "balanced_plus",
        "aggressive",
        "aggressive_plus",
        "smart_aggressive",
        "smart_aggressive_plus",
        "atlas_aggressive_live",
        "atlas_breakout_selective",
        "atlas_overlap_fast",
        "atlas_trend_guard",
        "atlas_hybrid_guarded",
        "khansaab_sniper_v1",
    ]

    lookbacks = [300, 320, 340, 360, 380, 400, 420, 440, 460, 480]
    rows = []

    for preset in preset_names:
        for lookback in lookbacks:
            result = run_backtest(symbol_name, preset_name=preset, lookback_m5=lookback)
            rows.append({
                "preset": preset,
                "lookback": lookback,
                "total_r": result["total_r"],
                "win_rate": result["win_rate"],
                "trades": result["trades"],
                "signals": result["signals"],
            })

    grouped = {}
    for row in rows:
        grouped.setdefault(row["preset"], []).append(row)

    summary = {preset: summarize_runs(grouped.get(preset, [])) for preset in preset_names}
    ranked = sorted(summary.items(), key=lambda item: (item[1].get("avg_total_r", -999), item[1].get("avg_win_rate", -999)), reverse=True)

    payload = {
        "ok": True,
        "symbol": symbol_name,
        "backtest_runs": len(rows),
        "lookbacks": lookbacks,
        "ranked": [{"preset": name, **stats} for name, stats in ranked],
        "samples": rows[:12],
    }
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
