import json
import sys
from datetime import datetime, timedelta

import MetaTrader5 as mt5
from mt5_symbol import resolve_gold_symbol


def fail(message, extra=None):
    payload = {"ok": False, "error": message}
    if extra is not None:
        payload["extra"] = extra
    print(json.dumps(payload))
    sys.exit(0)


def result_payload(result):
    if result is None:
        return None
    payload = result._asdict()
    request = payload.get("request")
    if request is not None:
        try:
            payload["request"] = request._asdict()
        except Exception:
            payload["request"] = str(request)
    return payload


def last_error_payload():
    err = mt5.last_error()
    if isinstance(err, tuple):
        return {"code": err[0], "message": err[1]}
    return {"raw": err}


def pick_filling_modes(symbol_info):
    preferred = []
    filling_mode = getattr(symbol_info, "filling_mode", None)
    if filling_mode is not None:
        preferred.append(int(filling_mode))
    for value in [getattr(mt5, "ORDER_FILLING_IOC", None), getattr(mt5, "ORDER_FILLING_FOK", None), getattr(mt5, "ORDER_FILLING_RETURN", None)]:
        if value is not None:
            preferred.append(int(value))
    unique = []
    for value in preferred:
        if value not in unique:
            unique.append(value)
    return unique or [0]


def to_dict(obj, fields):
    if obj is None:
        return None
    return {field: getattr(obj, field, None) for field in fields}


def get_snapshot():
    if not mt5.initialize():
        fail(f"initialize failed: {mt5.last_error()}")

    symbol = resolve_gold_symbol(mt5)
    symbol_name = symbol.name if symbol else "XAUUSD"

    positions = mt5.positions_get(symbol=symbol_name) or []
    orders = mt5.orders_get(symbol=symbol_name) or []
    date_to = datetime.now()
    date_from = date_to - timedelta(days=30)
    deals = mt5.history_deals_get(date_from, date_to) or []
    deals = [d for d in deals if getattr(d, "symbol", None) == symbol_name][-20:]

    payload = {
        "ok": True,
        "symbol": symbol_name,
        "positions": [
            to_dict(p, ["ticket", "symbol", "type", "volume", "price_open", "sl", "tp", "profit", "time"])
            for p in positions
        ],
        "orders": [
            to_dict(o, ["ticket", "symbol", "type", "volume_initial", "price_open", "sl", "tp", "state", "time_setup"])
            for o in orders
        ],
        "deals": [
            to_dict(d, ["ticket", "symbol", "type", "entry", "reason", "position_id", "volume", "price", "profit", "time"])
            for d in deals
        ],
    }
    mt5.shutdown()
    print(json.dumps(payload))


def close_position(ticket):
    if not mt5.initialize():
        fail(f"initialize failed: {mt5.last_error()}")

    positions = mt5.positions_get(ticket=int(ticket))
    if not positions:
        mt5.shutdown()
        fail("Position not found")

    position = positions[0]
    symbol = position.symbol
    symbol_info = mt5.symbol_info(symbol)
    tick = mt5.symbol_info_tick(symbol)
    if tick is None or symbol_info is None:
        mt5.shutdown()
        fail("Symbol tick unavailable")

    order_type = mt5.ORDER_TYPE_SELL if position.type == mt5.POSITION_TYPE_BUY else mt5.ORDER_TYPE_BUY
    price = tick.bid if position.type == mt5.POSITION_TYPE_BUY else tick.ask

    attempts = []
    for filling_mode in pick_filling_modes(symbol_info):
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": position.volume,
            "type": order_type,
            "position": position.ticket,
            "price": price,
            "deviation": 20,
            "magic": 20260404,
            "comment": "ATLAS close demo",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": filling_mode,
        }

        result = mt5.order_send(request)
        if result is None:
            attempts.append({"type_filling": filling_mode, "error": "order_send returned None", "last_error": last_error_payload()})
            continue

        payload = result_payload(result)
        attempts.append({"type_filling": filling_mode, "result": payload})
        if payload.get("retcode") == mt5.TRADE_RETCODE_DONE:
            mt5.shutdown()
            print(json.dumps({"ok": True, "result": payload, "attempts": attempts}))
            return

    extra = {"attempts": attempts, "last_error": last_error_payload()}
    mt5.shutdown()
    fail("Close request failed", extra)


def cancel_order(ticket):
    if not mt5.initialize():
        fail(f"initialize failed: {mt5.last_error()}")

    request = {
        "action": mt5.TRADE_ACTION_REMOVE,
        "order": int(ticket),
        "magic": 20260404,
        "comment": "ATLAS cancel demo",
    }
    result = mt5.order_send(request)
    mt5.shutdown()
    if result is None:
        fail("order_send returned None", {"last_error": last_error_payload()})

    print(json.dumps({"ok": True, "result": result_payload(result)}))


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "snapshot"
    if action == "snapshot":
        get_snapshot()
    elif action == "close" and len(sys.argv) > 2:
        close_position(sys.argv[2])
    elif action == "cancel" and len(sys.argv) > 2:
        cancel_order(sys.argv[2])
    else:
        fail("Invalid action")
