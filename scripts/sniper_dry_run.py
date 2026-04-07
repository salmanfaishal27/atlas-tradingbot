import json

import MetaTrader5 as mt5
from mt5_symbol import resolve_gold_symbol
from sniper_logic import evaluate_sniper


def fail(message):
    print(json.dumps({"ok": False, "error": message}))


def main():
    if not mt5.initialize():
        fail(f"initialize failed: {mt5.last_error()}")
        return

    symbol = resolve_gold_symbol(mt5)
    if symbol is None:
        fail("No gold symbol found")
        mt5.shutdown()
        return

    result = evaluate_sniper(mt5, symbol.name)
    print(json.dumps(result))
    mt5.shutdown()


if __name__ == "__main__":
    main()
