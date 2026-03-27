import json, time, importlib
import app
importlib.reload(app)

if not app.ORDER_EXECUTION_ENABLED:
    raise SystemExit('ATLAS_ENABLE_MT5_ORDERS not enabled')

store = app.store
report = {
    'preview': None,
    'execute': None,
    'position_seen_in_app': None,
    'close': None,
    'final_open_positions': None,
}

state = store.commit()
if not state['mt5']['handshake_verified']:
    raise SystemExit('MT5 handshake not verified')
if state.get('open_positions'):
    raise SystemExit(f"Unsafe to start: open_positions={state.get('open_positions')}")

preview = store.execute_supervised_strategy(
    strategy_code='BREAKOUT_RETEST_ADX',
    side='BUY',
    volume=0.01,
    confirm=False,
    comment='Atlas auto preview',
)
report['preview'] = {
    'status': preview.get('status'),
    'ok': preview.get('ok'),
    'message': preview.get('message'),
    'strategy': preview.get('plan', {}).get('strategy'),
    'entry_price': preview.get('plan', {}).get('entry_price'),
    'sl': preview.get('plan', {}).get('sl'),
    'tp': preview.get('plan', {}).get('tp'),
    'spread_points': preview.get('plan', {}).get('spread_points'),
    'preview_status': preview.get('plan', {}).get('preview', {}).get('status'),
    'preview_ok': preview.get('plan', {}).get('preview', {}).get('ok'),
}
if not preview.get('ok'):
    print(json.dumps(report, indent=2, default=str))
    raise SystemExit(1)

execute = store.execute_supervised_strategy(
    strategy_code='BREAKOUT_RETEST_ADX',
    side='BUY',
    volume=0.01,
    confirm=True,
    comment='Atlas auto live',
)
report['execute'] = {
    'status': execute.get('status'),
    'broker_retcode': (execute.get('result') or {}).get('broker', {}).get('retcode'),
    'broker_retcode_label': (execute.get('result') or {}).get('broker', {}).get('retcode_label'),
    'strategy_code': execute.get('plan', {}).get('strategy', {}).get('code'),
    'sl': execute.get('plan', {}).get('sl'),
    'tp': execute.get('plan', {}).get('tp'),
}

time.sleep(2)
store.bridge.last_snapshot = None
state = store.commit()
positions = state.get('positions') or []
if not positions:
    print(json.dumps(report, indent=2, default=str))
    raise SystemExit('No synced position after supervised execution')
position = positions[0]
report['position_seen_in_app'] = {
    'ticket': position.get('ticket'),
    'side': position.get('side'),
    'entry': position.get('entry'),
    'current': position.get('current'),
    'sl': position.get('sl'),
    'tp': position.get('tp'),
    'profit': position.get('profit'),
}

close = store.bridge.close_position(
    configured_path=state['mt5'].get('terminal_path'),
    detected_paths=state['mt5'].get('detected_paths'),
    ticket=int(position['ticket']),
    symbol=state.get('symbol') or 'XAUUSD',
    comment='Atlas auto exit',
)
report['close'] = {
    'ticket': int(position['ticket']),
    'broker_retcode': close.get('broker', {}).get('retcode'),
    'broker_retcode_label': close.get('broker', {}).get('retcode_label'),
    'closed_volume': close.get('closed_volume'),
    'remaining_volume': close.get('remaining_volume'),
}

time.sleep(2)
store.bridge.last_snapshot = None
state = store.commit()
report['final_open_positions'] = state.get('open_positions')
print(json.dumps(report, indent=2, default=str))
