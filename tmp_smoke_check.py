import json, importlib
import app
importlib.reload(app)
print('ORDER_EXECUTION_ENABLED', app.ORDER_EXECUTION_ENABLED)
s=app.store
state=s.commit()
print(json.dumps({
  'bot_status': state['bot_status'],
  'handshake_verified': state['mt5']['handshake_verified'],
  'terminal_trade_allowed': state['mt5'].get('terminal',{}).get('trade_allowed'),
  'tick': state['mt5']['tick'],
  'symbol_profile': {k: state['mt5']['symbol_profile'].get(k) for k in ['volume_min','volume_step','trade_stops_level','trade_freeze_level','digits','point']},
  'positions': state['positions']
}, indent=2, default=str))
preview=s.bridge.validate_order_request(
  configured_path=state['mt5'].get('terminal_path'),
  detected_paths=state['mt5'].get('detected_paths'),
  symbol='XAUUSD', side='BUY', volume=0.01,
  sl=float(state['mt5']['tick']['ask'])-5.0,
  tp=None, comment='Atlas smoke'
)
print('PREVIEW', json.dumps(preview, indent=2, default=str))
