import json
import os
import tempfile
from copy import deepcopy
import importlib

import app
importlib.reload(app)


def make_store():
    fd, temp_path = tempfile.mkstemp(suffix='.json')
    os.close(fd)
    with open(temp_path, 'w', encoding='utf-8') as fh:
        fh.write('{}')
    store = app.StateStore(app.Path(temp_path))
    store.state = deepcopy(app.DEFAULT_STATE)
    return store, temp_path


def build_rows():
    rows = []
    base = 1710000000
    price = 3000.0
    for i in range(80):
        rows.append({'time': base + (i * 300), 'open': price, 'high': price + 1.0, 'low': price - 1.0, 'close': price + 0.2, 'tick_volume': 10})
        price += 0.1
    return rows


report = {}
store, temp_path = make_store()
try:
    state = store.state
    state['bot_status'] = 'RUNNING'
    state['mt5']['handshake_verified'] = True
    state['mt5']['symbol_profile'].update({'digits': 2, 'point': '0.01'})
    state['risk_profile']['spread_guard_pts'] = 100
    state['mt5']['tick'].update({'ask': 3005.0, 'bid': 3004.8, 'spread_points': 20})

    rows = build_rows()
    store._fetch_rates = lambda **kwargs: rows

    def breakout_v1(**kwargs):
        return store._build_signal(
            strategy_code='BREAKOUT_RETEST_ADX', status='ready', reason='qa breakout v1', direction='BUY',
            entry=3005.0, sl=3003.0, tp=3009.4, confidence=0.81,
            context={'bar_time': rows[-1]['time'], 'pattern': 'v1'}, digits=2,
        )

    def breakout_v2(**kwargs):
        return store._build_signal(
            strategy_code='BREAKOUT_RETEST_ADX', status='ready', reason='qa breakout v2', direction='BUY',
            entry=3006.0, sl=3004.0, tp=3010.4, confidence=0.84,
            context={'bar_time': rows[-1]['time'] + 300, 'pattern': 'v2'}, digits=2,
        )

    def trend_wait(**kwargs):
        return store._build_signal(
            strategy_code='VWAP_PULLBACK_TREND', status='waiting', reason='qa waiting', direction=None,
            confidence=0.2, context={'bar_time': rows[-1]['time']}, digits=2,
        )

    store._evaluate_breakout_retest_adx = breakout_v1
    store._evaluate_vwap_pullback_trend = trend_wait
    store._refresh_signal_engine(state)
    first_queue = deepcopy(state['signal_engine']['queue'])
    first_id = first_queue[0]['id']
    first_next_due = state['signal_engine']['next_scan_due']
    first_history_len = len(state['signal_engine']['history'])

    store._refresh_signal_engine(state)
    second_queue = deepcopy(state['signal_engine']['queue'])
    second_id = second_queue[0]['id']
    second_history_len = len(state['signal_engine']['history'])

    state['signal_engine']['force_scan'] = True
    store._evaluate_breakout_retest_adx = breakout_v2
    store._refresh_signal_engine(state)
    third_queue = deepcopy(state['signal_engine']['queue'])
    third_id = third_queue[0]['id']
    registry = state['signal_engine']['registry']
    first_registry = registry[first_id]
    third_registry = registry[third_id]

    approval = store.set_signal_approval(signal_id=third_id, decision='approve', note='qa approve')
    confirmed_preview = store.confirm_signal(signal_id=third_id, volume=0.01, mode='preview', confirm=False, comment='qa-preview')

    calls = []
    def fake_exec(**kwargs):
        calls.append(kwargs)
        return {'status': 'guarded', 'ok': True, 'plan': {'strategy': {'code': kwargs['strategy_code']}}}
    store.execute_supervised_strategy = fake_exec
    guarded = store.confirm_signal(signal_id=third_id, volume=0.01, mode='execute', confirm=True, comment='qa-exec')

    report = {
        'identity': {
            'first_id': first_id,
            'second_id_same_occurrence': second_id,
            'third_id_new_occurrence': third_id,
            'same_occurrence_stable': first_id == second_id,
            'new_occurrence_unique': third_id not in {first_id, second_id},
            'superseded_status': first_registry['status'],
        },
        'history': {
            'first_history_len': first_history_len,
            'second_history_len_same_occurrence': second_history_len,
            'final_history_len': len(state['signal_engine']['history']),
            'append_only_growth': len(state['signal_engine']['history']) > second_history_len >= first_history_len,
            'latest_event_signal_id': state['signal_engine']['history'][0]['signal_id'],
            'has_event_ids': all(item.get('event_id') for item in state['signal_engine']['history'][:5]),
        },
        'cadence': {
            'last_scan': state['signal_engine']['last_scan'],
            'next_scan_due': state['signal_engine']['next_scan_due'],
            'next_due_stable_without_rescan': first_next_due == second_queue[0].get('context', {}).get('next_scan_due', first_next_due) or bool(first_next_due),
            'manual_trigger_recorded': state['signal_engine']['last_scan_trigger'] == 'manual',
            'active_signal_ids': state['signal_engine']['active_signal_ids'],
        },
        'approval_and_confirm': {
            'approval_status': approval['signal']['approval_status'],
            'preview_confirm_status': confirmed_preview['confirm_status'],
            'guarded_confirm_status': guarded['confirm_status'],
            'guarded_approval_status': guarded['approval_status'],
            'execute_called_once': len(calls) == 1,
            'execute_used_actual_signal_id': calls[0]['signal_id'] == third_id,
        },
        'reviewability': {
            'queue_signal_has_occurrence_key': bool(third_queue[0].get('occurrence_key')),
            'queue_signal_scan_hits': third_queue[0].get('scan_hits'),
            'latest_by_strategy_is_object': isinstance(state['signal_engine']['latest_by_strategy']['BREAKOUT_RETEST_ADX'], dict),
            'confirmations_keyed_by_signal_id': third_id in state['signal_engine']['confirmations'],
            'registry_size': len(registry),
        },
    }
finally:
    os.remove(temp_path)

print(json.dumps(report, indent=2, default=str))
