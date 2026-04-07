import json
import sys

from mt5_symbol import resolve_gold_symbol

try:
    import MetaTrader5 as mt5
except Exception as exc:
    print(json.dumps({"ok": False, "connected": False, "error": f"MetaTrader5 import failed: {exc}"}))
    sys.exit(0)


def main():
    initialized = mt5.initialize()
    if not initialized:
        err = mt5.last_error()
        print(json.dumps({"ok": False, "connected": False, "error": f"initialize failed: {err}"}))
        return

    terminal = mt5.terminal_info()
    account = mt5.account_info()

    if terminal is None or account is None:
        err = mt5.last_error()
        print(json.dumps({
            "ok": False,
            "connected": False,
            "error": f"terminal/account unavailable: {err}. Open MetaTrader 5 and login to your demo account first."
        }))
        mt5.shutdown()
        return

    symbol = resolve_gold_symbol(mt5)

    payload = {
        "ok": True,
        "connected": True,
        "account": {
            "login": account.login,
            "server": account.server,
            "balance": account.balance,
            "equity": account.equity,
            "leverage": account.leverage,
            "currency": account.currency,
        },
        "terminal": {
            "company": terminal.company,
            "name": terminal.name,
            "connected": terminal.connected,
            "trade_allowed": terminal.trade_allowed,
            "tradeapi_disabled": terminal.tradeapi_disabled,
            "path": terminal.path,
        },
        "symbol": {
            "name": symbol.name if symbol else None,
            "visible": symbol.visible if symbol else None,
            "point": symbol.point if symbol else None,
            "volume_min": symbol.volume_min if symbol else None,
        },
    }
    print(json.dumps(payload))
    mt5.shutdown()


if __name__ == "__main__":
    main()
