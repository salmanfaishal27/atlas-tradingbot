import json, importlib, time
import app
importlib.reload(app)

if not app.ORDER_EXECUTION_ENABLED:
    raise SystemExit('ATLAS_ENABLE_MT5_ORDERS not enabled')

store = app.store
report = {
    'tested': [],
    'blocked': None,
    'order': None,
    'position_seen_in_app': None,
    'modify': None,
    'sync_after_modify': None,
    'close': None,
}

state = store.commit()
report['tested'].append('initial_commit')
if not state['mt5']['handshake_verified']:
    report['blocked'] = 'MT5 handshake not verified.'
    print(json.dumps(report, indent=2, default=str))
    raise SystemExit(1)
if not state['mt5'].get('terminal', {}).get('trade_allowed'):
    report['blocked'] = 'Trade not allowed on connected terminal/account.'
    print(json.dumps(report, indent=2, default=str))
    raise SystemExit(1)
if state.get('open_positions'):
    report['blocked'] = f"Unsafe to start: existing open positions={state.get('open_positions')}"
    print(json.dumps(report, indent=2, default=str))
    raise SystemExit(1)

ask = float(state['mt5']['tick']['ask'])
entry_sl = round(ask - 5.00, 2)
preview = store.bridge.validate_order_request(
    configured_path=state['mt5'].get('terminal_path'),
    detected_paths=state['mt5'].get('detected_paths'),
    symbol='XAUUSD', side='BUY', volume=0.01,
    sl=entry_sl, tp=None, comment='Atlas smoke'
)
report['tested'].append('order_preview')
report['preview'] = {
    'ok': preview['ok'],
    'status': preview['status'],
    'price': preview['price'],
    'sl': preview['sl'],
    'spread_points': preview['spread_points'],
    'issues': preview['issues'],
    'warnings': preview['warnings'],
    'broker_check_retcode': (preview.get('broker_check') or {}).get('retcode'),
    'broker_check_comment': (preview.get('broker_check') or {}).get('comment'),
}
if not preview['ok']:
    report['blocked'] = 'Preview failed.'
    print(json.dumps(report, indent=2, default=str))
    raise SystemExit(1)

order = store.bridge.send_order(
    configured_path=state['mt5'].get('terminal_path'),
    detected_paths=state['mt5'].get('detected_paths'),
    symbol='XAUUSD', side='BUY', volume=0.01,
    sl=entry_sl, tp=None, comment='Atlas smoke'
)
report['tested'].append('send_order')
report['order'] = {
    'requested_side': 'BUY',
    'symbol': 'XAUUSD',
    'volume': 0.01,
    'request_price': order['preview']['price'],
    'request_sl': order['preview']['sl'],
    'broker_retcode': order['broker'].get('retcode'),
    'broker_retcode_label': order['broker'].get('retcode_label'),
    'broker_deal': order['broker'].get('deal'),
    'broker_order': order['broker'].get('order'),
    'broker_price': order['broker'].get('price'),
    'broker_volume': order['broker'].get('volume'),
    'broker_comment': order['broker'].get('comment'),
  }

time.sleep(2)
store.bridge.last_snapshot = None
state = store.commit()
report['tested'].append('sync_after_entry')
positions = [p for p in state['positions'] if str(p.get('ticket')) == str(report['order']['broker_order']) or str(p.get('ticket')) == str(report['order']['broker_deal'])]
if not positions:
    positions = state['positions']
if not positions:
    report['blocked'] = 'Order sent but no open position appeared in app sync.'
    print(json.dumps(report, indent=2, default=str))
    raise SystemExit(1)
position = positions[0]
report['position_seen_in_app'] = {
    'ticket': position.get('ticket'),
    'side': position.get('side'),
    'entry': position.get('entry'),
    'current': position.get('current'),
    'sl': position.get('sl'),
    'volume': position.get('volume'),
    'profit': position.get('profit'),
    'status': position.get('status'),
}

# supervised trailing-style tighten: move SL sharply closer while keeping it safely below current bid
entry = float(position['entry'])
current = float(position['current'])
current_sl = float(position['sl']) if position.get('sl') not in (None, '') else 0.0
candidate_sl = round(min(entry - 0.30, current - 0.30), 2)
if candidate_sl <= current_sl:
    candidate_sl = round(current_sl + 0.30, 2)
if candidate_sl >= current:
    report['blocked'] = f'Unsafe modify candidate: current={current}, current_sl={current_sl}, candidate={candidate_sl}'
    print(json.dumps(report, indent=2, default=str))
    raise SystemExit(1)

modify = store.bridge.move_position_sltp(
    configured_path=state['mt5'].get('terminal_path'),
    detected_paths=state['mt5'].get('detected_paths'),
    ticket=int(position['ticket']),
    symbol='XAUUSD',
    sl=candidate_sl,
    tp=None,
)
report['tested'].append('broker_sltp_modify')
report['modify'] = {
    'ticket': int(position['ticket']),
    'before_sl': current_sl,
    'requested_new_sl': candidate_sl,
    'after_sl': modify['after'].get('sl'),
    'broker_retcode': modify['broker'].get('retcode'),
    'broker_retcode_label': modify['broker'].get('retcode_label'),
    'broker_comment': modify['broker'].get('comment'),
}

time.sleep(2)
store.bridge.last_snapshot = None
state = store.commit()
report['tested'].append('sync_after_modify')
mod_pos = next((p for p in state['positions'] if str(p.get('ticket')) == str(position['ticket'])), None)
report['sync_after_modify'] = None if mod_pos is None else {
    'ticket': mod_pos.get('ticket'),
    'sl': mod_pos.get('sl'),
    'current': mod_pos.get('current'),
    'profit': mod_pos.get('profit'),
    'trailing': mod_pos.get('trailing'),
}

close = store.bridge.close_position(
    configured_path=state['mt5'].get('terminal_path'),
    detected_paths=state['mt5'].get('detected_paths'),
    ticket=int(position['ticket']),
    symbol='XAUUSD',
    comment='Atlas smoke exit',
)
report['tested'].append('close_position')
report['close'] = {
    'ticket': int(position['ticket']),
    'closed_volume': close.get('closed_volume'),
    'remaining_volume': close.get('remaining_volume'),
    'partial': close.get('partial'),
    'broker_retcode': close['broker'].get('retcode'),
    'broker_retcode_label': close['broker'].get('retcode_label'),
    'broker_deal': close['broker'].get('deal'),
    'broker_order': close['broker'].get('order'),
    'broker_price': close['broker'].get('price'),
    'broker_comment': close['broker'].get('comment'),
}

time.sleep(2)
store.bridge.last_snapshot = None
state = store.commit()
report['tested'].append('final_sync')
report['final_open_positions'] = state.get('open_positions')
report['final_positions'] = state.get('positions')
print(json.dumps(report, indent=2, default=str))
