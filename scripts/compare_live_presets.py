import json

import MetaTrader5 as mt5

from mt5_symbol import resolve_gold_symbol
from backtest_sniper import run_backtest

PRESETS = ["conservative", "aggressive", "atlas_tuned_v1", "atlas_aggressive_live"]
LOOKBACKS = [320, 440, 560, 760, 920, 1200]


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
    rows = []
    for preset in PRESETS:
        for lookback in LOOKBACKS:
            result = run_backtest(symbol_name, preset_name=preset, lookback_m5=lookback)
            rows.append({
                "preset": preset,
                "lookback": lookback,
                "trades": result["trades"],
                "win_rate": result["win_rate"],
                "total_r": result["total_r"],
                "signals": result["signals"],
            })
    print(json.dumps({"ok": True, "symbol": symbol_name, "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
