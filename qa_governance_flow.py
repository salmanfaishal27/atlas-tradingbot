from __future__ import annotations

from copy import deepcopy

import app as atlas


def make_rows() -> list[dict]:
    rows = []
    price = 3000.0
    for i in range(36):
        rows.append({"open": price, "high": price + 1.2, "low": price - 1.0, "close": price + 0.2, "time": i})
        price += 0.1
    rows[-8] = {"open": 3001.0, "high": 3005.0, "low": 3000.0, "close": 3002.0, "time": 100}
    rows[-7] = {"open": 3002.0, "high": 3006.0, "low": 3001.0, "close": 3003.0, "time": 101}
    rows[-6] = {"open": 3003.0, "high": 3007.0, "low": 3002.0, "close": 3004.0, "time": 102}
    rows[-5] = {"open": 3004.0, "high": 3008.0, "low": 3003.0, "close": 3005.0, "time": 103}
    rows[-4] = {"open": 3005.0, "high": 3009.0, "low": 3004.0, "close": 3006.0, "time": 104}
    rows[-3] = {"open": 3006.0, "high": 3010.0, "low": 3005.0, "close": 3007.0, "time": 105}
    rows[-2] = {"open": 3007.0, "high": 3011.0, "low": 3006.0, "close": 3008.0, "time": 106}
    rows[-1] = {"open": 3009.0, "high": 3014.0, "low": 3009.8, "close": 3013.0, "time": 107}
    return rows


class SimBridge:
    def __init__(self) -> None:
        self.executed = False

    def snapshot(self, configured_path=None, detected_paths=None, symbol='XAUUSD', force=False):
        deals = []
        orders = []
        positions = []
        if self.executed:
            orders = [{"ticket": 9001, "symbol": symbol}]
            deals = [
                {"ticket": 7001, "order": 9001, "position_id": 5001, "symbol": symbol, "entry": 0, "type": 0, "price": 3013.2, "volume": 0.03, "comment": "BREAKOUT_RETEST_ADX", "reason": "signal_entry", "time": 1711111111},
                {"ticket": 7002, "order": 9001, "position_id": 5001, "symbol": symbol, "entry": 1, "type": 0, "price": 3018.8, "profit": 18.5, "commission": -0.6, "swap": 0.0, "volume": 0.03, "comment": "tp_hit", "reason": "take_profit", "time": 1711111211},
            ]
        return {
            "connected": True,
            "module_available": True,
            "terminal_path": "C:/MT5/terminal64.exe",
            "path_used": "C:/MT5/terminal64.exe",
            "initialize_mode": "simulated",
            "handshake_verified": True,
            "smoke_test": {"package": True, "initialize": True, "account": True, "symbol": True, "tick": True},
            "version": [5, 0, 0],
            "error": None,
            "account": {"login": 123456, "server": "Demo-Server", "balance": 10000.0, "equity": 10018.0, "profit": 18.0, "leverage": 100, "name": "Demo User", "currency": "USD", "trade_allowed": True, "trade_expert": True},
            "terminal_info": {"company": "MetaQuotes", "name": "MT5", "path": "C:/MT5/terminal64.exe", "dlls_disabled": False, "tradeapi_disabled": False},
            "symbol": {"name": symbol, "digits": 2, "point": 0.01, "trade_mode": 4, "trade_contract_size": 100.0, "volume_min": 0.01, "volume_max": 1.0, "volume_step": 0.01, "trade_stops_level": 10, "trade_freeze_level": 0, "spread": 12, "description": "Gold"},
            "tick": {"bid": 3013.0, "ask": 3013.2, "time": 1711111111},
            "positions": positions,
            "orders": [],
            "history_orders": orders,
            "history_deals": deals,
            "history_window_days": 30,
            "order_execution_enabled": True,
            "can_trade": True,
            "timestamp": atlas.iso_now(),
        }

    def validate_order_request(self, **kwargs):
        return {
            "requested_symbol": kwargs.get('symbol', 'XAUUSD'),
            "side": kwargs.get('side'),
            "volume": kwargs.get('volume'),
            "price": kwargs.get('price') or 3013.2,
            "sl": kwargs.get('sl'),
            "tp": kwargs.get('tp'),
            "comment": kwargs.get('comment'),
            "deviation": kwargs.get('deviation'),
            "symbol_profile": {"digits": 2, "point": 0.01, "volume_min": 0.01, "volume_step": 0.01, "volume_max": 1.0},
            "tick": {"bid": 3013.0, "ask": 3013.2},
            "broker_check": {"ok": True},
        }

    def send_order(self, **kwargs):
        self.executed = True
        return {
            "ok": True,
            "status": "executed",
            "broker": {"retcode": 10009, "retcode_label": "DONE", "raw": {"order": 9001, "deal": 7001}},
            "request": kwargs,
        }


def main() -> None:
    atlas.ORDER_EXECUTION_ENABLED = True
    atlas.store.state = deepcopy(atlas.DEFAULT_STATE)
    atlas.store.state['auto_trading']['min_confidence'] = 0.99
    atlas.store.bridge = SimBridge()
    atlas.store._fetch_rates = lambda **kwargs: make_rows()  # type: ignore[method-assign]
    atlas.store._adx_series = lambda rows, period=14: [15.0] * (len(rows) - 2) + [22.0, 28.0]  # type: ignore[method-assign]

    atlas.update_operator_config(atlas.OperatorConfigUpdate(
        volume_lot=0.03,
        strategy_mode='single',
        strategy_code='BREAKOUT_RETEST_ADX',
        indicator_mode='single_indicator_review',
        single_indicator='ADX',
        note='qa guard check',
    ))
    try:
        atlas.run_action(atlas.ActionPayload(action='start_bot'))
        raise AssertionError('start_bot should be blocked in single-indicator mode')
    except atlas.HTTPException as exc:
        assert exc.status_code == 409

    atlas.update_operator_config(atlas.OperatorConfigUpdate(
        volume_lot=0.03,
        strategy_mode='single',
        strategy_code='BREAKOUT_RETEST_ADX',
        indicator_mode='strategy_default',
        single_indicator='ADX',
        note='qa execution path',
    ))
    atlas.run_action(atlas.ActionPayload(action='start_bot'))
    state = atlas.store.get()
    assert state['bot_status'] == 'RUNNING'
    assert state['signal_engine']['queue']
    signal = state['signal_engine']['queue'][0]
    signal_id = signal['signal_id']
    assert signal['strategy_code'] == 'BREAKOUT_RETEST_ADX'

    atlas.decide_signal_approval(signal_id, atlas.SignalApprovalPayload(decision='approve', note='QA approve'))
    atlas.confirm_signal(signal_id, atlas.SignalConfirmPayload(volume=0.03, mode='execute', confirm=True, comment='QA execution'))

    refreshed = atlas.store.get()
    history = refreshed['mt5']['history']
    assert history['closed_trade_count'] >= 1
    broker_trade = history['closed_trades'][0]
    assert broker_trade['audit']['exit_order_ticket'] == '9001'
    assert broker_trade['result'] == 'WIN'

    events = [item['event'] for item in refreshed['signal_engine']['history']]
    for expected in ['created', 'approved', 'executed', 'closed']:
        assert expected in events, events

    atlas.run_action(atlas.ActionPayload(action='stop_bot'))
    stopped = atlas.store.get()
    assert stopped['bot_status'] == 'STOPPED'
    assert stopped['signal_engine']['status'] == 'stopped'
    assert stopped['signal_engine']['queue'] == []
    assert stopped['auto_trading']['enabled'] is False

    print('PASS: governance + operator config + broker audit path verified')


if __name__ == '__main__':
    main()
