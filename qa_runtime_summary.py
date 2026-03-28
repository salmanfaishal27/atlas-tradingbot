import json

import app

state = app.store.state
state['operator_controls']['selected_environment'] = 'REAL'
state['environment'] = 'REAL'
state['bot_status'] = 'PAUSED'
state['open_positions'] = 0
state['positions'] = []
state['mt5']['handshake_verified'] = True
state['mt5']['login_state_hint'] = 'QA handshake OK.'
state['mt5']['account']['environment_hint'] = 'REAL'
state['account_environment_detected'] = 'REAL'
state['mt5']['tick'].update({'spread_points': 18, 'ask': 3005.0, 'bid': 3004.8})
state['mt5']['symbol_profile'].update({
    'requested_symbol': 'XAUUSD',
    'volume_min': '0.01',
    'volume_step': '0.01',
    'volume_max': '100.00',
})
app.store.bridge.last_snapshot = None

summary_body = app.get_runtime_summary()
summary = summary_body['runtime_summary']
start_body = app.run_action(app.ActionPayload(action='start_bot', entity_id=None, value=None))
start_summary = start_body['state']['runtime_summary']

with open('templates/dashboard.html', 'r', encoding='utf-8') as fh:
    dashboard_template = fh.read()
with open('static/app.js', 'r', encoding='utf-8') as fh:
    dashboard_js = fh.read()

report = {
    'runtime_summary_fields': {
        'strategy_name': summary.get('strategy_name'),
        'symbol': summary.get('symbol'),
        'timeframe': summary.get('timeframe'),
        'signal_basis_present': bool(summary.get('signal_basis')),
        'indicator_params_count': len((summary.get('indicator_basis') or {}).get('params') or []),
        'volume_mode': (summary.get('volume') or {}).get('mode'),
        'effective_lot': (summary.get('volume') or {}).get('effective_lot'),
        'environment': summary.get('environment'),
        'account_environment_detected': summary.get('account_environment_detected'),
        'session_authorization_model': (summary.get('session_authorization') or {}).get('model'),
        'guard_items': len(summary.get('guard_status') or []),
        'read_only': summary.get('read_only'),
    },
    'start_bot_flow': {
        'message': start_body.get('message'),
        'bot_status_after': start_body['state'].get('bot_status'),
        'auto_trading_status_after': (start_body['state'].get('auto_trading') or {}).get('status'),
        'session_authorized_after': (start_body['state'].get('auto_trading') or {}).get('session_authorized'),
        'runtime_summary_preserved': start_summary.get('strategy_code') == summary.get('strategy_code') and start_summary.get('symbol') == summary.get('symbol'),
        'real_session_guard_present': any(item.get('label') == 'REAL session authorization' for item in start_summary.get('guard_status') or []),
    },
    'ui_wiring': {
        'dashboard_contains_runtime_heading': 'Runtime config summary' in dashboard_template,
        'dashboard_contains_start_bot_label': 'Start Bot' in dashboard_template,
        'dashboard_contains_emergency_stop': 'Emergency Stop' in dashboard_template,
        'start_modal_reads_runtime_summary': 'Review runtime config before Start Bot' in dashboard_js,
        'start_modal_mentions_session_level_auth': 'session-level' in dashboard_js,
        'operator_config_has_environment_select': 'name="selected_environment"' in dashboard_js,
    },
}

print(json.dumps(report, indent=2))
