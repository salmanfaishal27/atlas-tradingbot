import json, time, importlib
import app
importlib.reload(app)

store = app.store
report = {
    'precheck': {},
    'signal_consumed': None,
    'preview': None,
    'execute': None,
    'position_seen_in_app': None,
    'close': None,
    'final_open_positions': None,
    'final_positions': None,
}

state = store.commit()
report['precheck'] = {
    'order_execution_enabled': app.ORDER_EXECUTION_ENABLED,
    'handshake_verified': state['mt5']['handshake_verified'],
    'server': state['mt5']['account'].get('server'),
    'login': state['mt5']['account'].get('login'),
    'open_positions': state.get('open_positions'),
    'terminal_trade_allowed': state['mt5'].get('terminal', {}).get('trade_allowed'),
}

if not app.ORDER_EXECUTION_ENABLED:
    raise SystemExit('ATLAS_ENABLE_MT5_ORDERS not enabled')
if not state['mt5']['handshake_verified']:
    raise SystemExit('MT5 handshake not verified')
if not str(state['mt5']['account'].get('server', '')).lower().endswith('demo'):
    raise SystemExit(f"Not demo server: {state['mt5']['account'].get('server')}")
if state.get('open_positions'):
    raise SystemExit(f"Unsafe to start: open_positions={state.get('open_positions')}")

signal_id = state.get('signal_engine', {}).get('latest_signal_id')
if not signal_id:
    raise SystemExit('No actionable live signal')

signal = store._find_signal(state, signal_id)
report['signal_consumed'] = {k: signal.get(k) for k in [
    'id', 'signal_id', 'occurrence_key', 'strategy_code', 'direction', 'status', 'confirm_status',
    'reason', 'guard_issues', 'confidence', 'entry', 'sl', 'tp', 'rr', 'created_at'
]}

preview = store.confirm_signal(
    signal_id=signal_id,
    volume=0.01,
    mode='preview',
    confirm=False,
    comment='Atlas signal smoke preview',
)
report['preview'] = {
    'status': preview.get('status'),
    'ok': preview.get('ok'),
    'signal_status': preview.get('signal_status'),
    'confirm_status': preview.get('confirm_status'),
    'message': preview.get('message'),
    'plan': {
        'strategy_code': (preview.get('plan') or {}).get('strategy', {}).get('code'),
        'side': (preview.get('plan') or {}).get('side'),
        'volume': (preview.get('plan') or {}).get('volume'),
        'entry_price': (preview.get('plan') or {}).get('entry_price'),
        'sl': (preview.get('plan') or {}).get('sl'),
        'tp': (preview.get('plan') or {}).get('tp'),
        'spread_points': (preview.get('plan') or {}).get('spread_points'),
        'guards': (preview.get('plan') or {}).get('guards'),
        'preview_ok': ((preview.get('plan') or {}).get('preview') or {}).get('ok'),
        'preview_status': ((preview.get('plan') or {}).get('preview') or {}).get('status'),
    },
}
if not preview.get('ok'):
    print(json.dumps(report, indent=2, default=str))
    raise SystemExit('Preview failed')

execute = store.confirm_signal(
    signal_id=signal_id,
    volume=0.01,
    mode='execute',
    confirm=True,
    comment='Atlas signal smoke live',
)
report['execute'] = {
    'status': execute.get('status'),
    'ok': execute.get('ok'),
    'signal_status': execute.get('signal_status'),
    'confirm_status': execute.get('confirm_status'),
    'strategy_code': (execute.get('plan') or {}).get('strategy', {}).get('code'),
    'side': (execute.get('plan') or {}).get('side'),
    'volume': (execute.get('plan') or {}).get('volume'),
    'entry_price': (execute.get('plan') or {}).get('entry_price'),
    'sl': (execute.get('plan') or {}).get('sl'),
    'tp': (execute.get('plan') or {}).get('tp'),
    'broker': (execute.get('result') or {}).get('broker'),
    'position_ticket': (execute.get('result') or {}).get('position_ticket'),
}

time.sleep(3)
store.bridge.last_snapshot = None
state = store.commit()
positions = state.get('positions') or []
if not positions:
    print(json.dumps(report, indent=2, default=str))
    raise SystemExit('No synced position after confirm-from-signal execution')
position = positions[0]
report['position_seen_in_app'] = {k: position.get(k) for k in [
    'ticket', 'side', 'entry', 'current', 'sl', 'tp', 'profit', 'status', 'symbol', 'lot', 'strategy'
]}

close = store.bridge.close_position(
    configured_path=state['mt5'].get('terminal_path'),
    detected_paths=state['mt5'].get('detected_paths'),
    ticket=int(position['ticket']),
    symbol=state.get('symbol') or 'XAUUSD',
    comment='Atlas signal smoke exit',
)
report['close'] = {
    'ticket': int(position['ticket']),
    'broker': close.get('broker'),
    'closed_volume': close.get('closed_volume'),
    'remaining_volume': close.get('remaining_volume'),
}

time.sleep(3)
store.bridge.last_snapshot = None
state = store.commit()
report['final_open_positions'] = state.get('open_positions')
report['final_positions'] = state.get('positions')
print(json.dumps(report, indent=2, default=str))
