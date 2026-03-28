import json
from copy import deepcopy

import app

state = app.store.state
original = deepcopy(state)
try:
    state['operator_controls']['selected_environment'] = 'REAL'
    state['environment'] = 'REAL'
    state['bot_status'] = 'PAUSED'
    state['positions'] = []
    state['open_positions'] = 0
    state['mt5']['handshake_verified'] = True
    state['mt5']['login_state_hint'] = 'QA handshake OK.'
    state['mt5']['account']['login'] = '123456'
    state['mt5']['account']['server'] = 'Broker-Real'
    state['mt5']['account']['environment_hint'] = 'REAL'
    state['account_environment_detected'] = 'REAL'
    state['mt5']['tick'].update({'spread_points': 18, 'ask': 3005.0, 'bid': 3004.8})
    state['mt5']['symbol_profile'].update({
        'requested_symbol': 'XAUUSD',
        'volume_min': '0.01',
        'volume_step': '0.01',
        'volume_max': '100.00',
    })
    state['auto_trading']['enabled'] = False
    state['auto_trading']['session_authorized'] = False
    state['auto_trading']['authorized_environment'] = None

    start = app.run_action(app.ActionPayload(action='start_bot', entity_id=None, value=None))
    summary = start['state']['runtime_summary']
    report = {
        'start_message': start['message'],
        'environment': start['state']['environment'],
        'bot_status': start['state']['bot_status'],
        'auto_enabled': start['state']['auto_trading']['enabled'],
        'session_authorized': start['state']['auto_trading']['session_authorized'],
        'authorized_environment': start['state']['auto_trading']['authorized_environment'],
        'runtime_summary_environment': summary.get('environment'),
        'runtime_summary_account_hint': summary.get('account_environment_detected'),
        'runtime_summary_session_active': (summary.get('session_authorization') or {}).get('active'),
        'runtime_summary_session_model': (summary.get('session_authorization') or {}).get('model'),
        'guard_labels': [item.get('label') for item in summary.get('guard_status') or []],
    }
    assert report['environment'] == 'REAL'
    assert report['session_authorized'] is True
    assert report['authorized_environment'] == 'REAL'
    assert report['runtime_summary_session_active'] is True
    print(json.dumps(report, indent=2))
finally:
    app.store.state = original
    app.store.commit()
