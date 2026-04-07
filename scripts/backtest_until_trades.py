import json

import MetaTrader5 as mt5

from mt5_symbol import resolve_gold_symbol
from backtest_sniper import run_backtest


TARGET_TRADES = 50
PRESETS = ["conservative", "smart_aggressive", "aggressive", "balanced"]
LOOKBACK_START = 300
LOOKBACK_STEP = 20
LOOKBACK_MAX = 2000


def get_symbol_name():
    if not mt5.initialize():
        raise RuntimeError(f"initialize failed: {mt5.last_error()}")
    symbol = resolve_gold_symbol(mt5)
    mt5.shutdown()
    if symbol is None:
        raise RuntimeError("No gold symbol found")
    return symbol.name


def main():
    symbol_name = get_symbol_name()
    preset_results = {}

    for preset in PRESETS:
        runs = []
        total_trades = 0
        lookback = LOOKBACK_START
        while total_trades < TARGET_TRADES and lookback <= LOOKBACK_MAX:
            result = run_backtest(symbol_name, preset_name=preset, lookback_m5=lookback)
            runs.append({
                "lookback": lookback,
                "trades": result["trades"],
                "signals": result["signals"],
                "wins": result["wins"],
                "losses": result["losses"],
                "win_rate": result["win_rate"],
                "total_r": result["total_r"],
                "avg_r": result["avg_r"],
            })
            total_trades += result["trades"]
            lookback += LOOKBACK_STEP

        total_wins = sum(r["wins"] for r in runs)
        total_losses = sum(r["losses"] for r in runs)
        total_r = sum(r["total_r"] for r in runs)
        total_signals = sum(r["signals"] for r in runs)
        total_trade_count = sum(r["trades"] for r in runs)

        preset_results[preset] = {
            "runs": len(runs),
            "total_trades": total_trade_count,
            "total_signals": total_signals,
            "total_wins": total_wins,
            "total_losses": total_losses,
            "aggregate_win_rate": round((total_wins / total_trade_count * 100) if total_trade_count else 0.0, 2),
            "aggregate_total_r": round(total_r, 4),
            "aggregate_avg_r_per_run": round((total_r / len(runs)) if runs else 0.0, 4),
            "sample_runs": runs[:10],
        }

    ranked = sorted(
        [{"preset": name, **stats} for name, stats in preset_results.items()],
        key=lambda x: (x["aggregate_total_r"], x["aggregate_win_rate"]),
        reverse=True,
    )

    payload = {
        "ok": True,
        "symbol": symbol_name,
        "target_trades": TARGET_TRADES,
        "ranked": ranked,
    }
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
