from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy
import importlib

import app
app = importlib.reload(app)


def make_store():
    fd, temp_path = tempfile.mkstemp(suffix='.json')
    os.close(fd)
    with open(temp_path, 'w', encoding='utf-8') as fh:
        fh.write('{}')
    store = app.StateStore(app.Path(temp_path))
    store.state = deepcopy(app.DEFAULT_STATE)
    return store, temp_path


report = {}
store, temp_path = make_store()
try:
    state = store.state
    state['bot_status'] = 'RUNNING'
    state['environment'] = 'DEMO'
    state['auto_trading']['enabled'] = True
    state['auto_trading']['session_authorized'] = True
    state['mt5']['handshake_verified'] = True
    state['mt5']['symbol_profile'].update({'digits': 2, 'point': '0.01'})
    state['mt5']['tick'].update({'ask': 3010.2, 'bid': 3010.0, 'spread_points': 9})
    state['risk_profile']['spread_guard_pts'] = 25

    context = {
        'session_context': {'label': 'London', 'allowed': True, 'configured_sessions': ['London', 'New York']},
        'source': 'qa_rr_floor_flow',
    }

    low_rr_signal = store._apply_confidence_gate(
        strategy_code='BREAKOUT_RETEST_ADX',
        direction='BUY',
        entry=3010.2,
        sl=3009.2,
        tp=3012.0,
        digits=2,
        reason='QA low RR breakout.',
        guard_issues=[],
        context=context,
        factors=[
            store._confidence_factor(key='session_quality', label='Session quality', score=1.0, weight=15, passed=True, detail='London allowed', blocking=True),
            store._confidence_factor(key='spread_quality', label='Spread quality', score=0.9, weight=15, passed=True, detail='9 pts vs 25 pts guard', blocking=True),
            store._confidence_factor(key='rr_quality', label='RR floor', score=0.75, weight=15, passed=False, detail='RR 1.80 vs hard floor 1.90', blocking=True),
            store._confidence_factor(key='adx_expansion', label='ADX expansion', score=0.9, weight=20, passed=True, detail='ADX rising'),
            store._confidence_factor(key='break_close_strength', label='Break close strength', score=0.8, weight=18, passed=True, detail='Break close solid'),
            store._confidence_factor(key='retest_hold', label='Retest hold', score=0.82, weight=17, passed=True, detail='Retest holds'),
        ],
    )

    blocked_plan_message = None
    try:
        store.build_supervised_strategy_plan(
            state=state,
            strategy_code='BREAKOUT_RETEST_ADX',
            side='BUY',
            volume=0.01,
            signal=low_rr_signal,
        )
    except app.HTTPException as exc:
        blocked_plan_message = str(exc.detail)

    store.bridge.validate_order_request = lambda **kwargs: {'ok': True, 'status': 'preview', 'request': kwargs}
    fallback_plan = store.build_supervised_strategy_plan(
        state=state,
        strategy_code='LIQUIDITY_SWEEP_SCALP',
        side='BUY',
        volume=0.01,
        signal=None,
    )

    report = {
        'low_rr_signal': {
            'status': low_rr_signal['status'],
            'guard_issues': low_rr_signal['guard_issues'],
            'rr': low_rr_signal['context']['confidence']['rr'],
            'rr_floor': low_rr_signal['context']['confidence']['rr_floor'],
            'passed_count': low_rr_signal['context']['confidence']['passed_count'],
            'rr_factor_passed': next(item for item in low_rr_signal['context']['confidence']['factors'] if item['key'] == 'rr_quality')['passed'],
        },
        'blocked_plan_message': blocked_plan_message,
        'fallback_plan': {
            'strategy_code': fallback_plan['source_strategy_code'],
            'rr': fallback_plan['rr'],
            'rr_floor': fallback_plan['rr_floor'],
            'rr_target': fallback_plan['rr_target'],
        },
    }

    assert low_rr_signal['status'] == 'guarded'
    assert any(item.startswith('rr_below_floor:') for item in low_rr_signal['guard_issues'])
    assert report['low_rr_signal']['rr_factor_passed'] is False
    assert blocked_plan_message and ('hard floor' in blocked_plan_message.lower() or 'belum ready' in blocked_plan_message.lower())
    assert fallback_plan['rr'] >= fallback_plan['rr_floor']
    assert fallback_plan['rr_target'] >= fallback_plan['rr_floor']
finally:
    os.remove(temp_path)

print(json.dumps(report, indent=2))
