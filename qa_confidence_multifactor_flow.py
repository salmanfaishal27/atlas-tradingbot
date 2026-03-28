from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy
import importlib

import app
app = importlib.reload(app)
app.ORDER_EXECUTION_ENABLED = True


def make_store():
    fd, temp_path = tempfile.mkstemp(suffix='.json')
    os.close(fd)
    with open(temp_path, 'w', encoding='utf-8') as fh:
        fh.write('{}')
    store = app.StateStore(app.Path(temp_path))
    store.state = deepcopy(app.DEFAULT_STATE)
    return store, temp_path


store, temp_path = make_store()
report = {}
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

    base_context = {
        'session_context': {'label': 'London', 'allowed': True, 'configured_sessions': ['London', 'New York']},
        'source': 'qa_confidence_multifactor',
    }

    strong_signal = store._apply_confidence_gate(
        strategy_code='BREAKOUT_RETEST_ADX',
        direction='BUY',
        entry=3010.2,
        sl=3008.8,
        tp=3013.4,
        digits=2,
        reason='QA strong breakout.',
        guard_issues=[],
        context=base_context,
        factors=[
            store._confidence_factor(key='session_quality', label='Session quality', score=1.0, weight=15, passed=True, detail='London allowed', blocking=True),
            store._confidence_factor(key='spread_quality', label='Spread quality', score=0.92, weight=15, passed=True, detail='9 pts vs 25 pts guard', blocking=True),
            store._confidence_factor(key='rr_quality', label='RR floor', score=1.0, weight=15, passed=True, detail='RR 2.29 vs hard floor 1.90', blocking=True),
            store._confidence_factor(key='adx_expansion', label='ADX expansion', score=0.88, weight=20, passed=True, detail='ADX rising'),
            store._confidence_factor(key='break_close_strength', label='Break close strength', score=0.8, weight=18, passed=True, detail='Close extends cleanly'),
            store._confidence_factor(key='retest_hold', label='Retest hold', score=0.84, weight=17, passed=True, detail='Retest still holding'),
        ],
    )

    weak_signal = store._apply_confidence_gate(
        strategy_code='LIQUIDITY_SWEEP_SCALP',
        direction='SELL',
        entry=3010.0,
        sl=3011.1,
        tp=3008.5,
        digits=2,
        reason='QA weak sweep.',
        guard_issues=[],
        context=base_context,
        factors=[
            store._confidence_factor(key='session_quality', label='Session quality', score=1.0, weight=15, passed=True, detail='London allowed', blocking=True),
            store._confidence_factor(key='spread_quality', label='Spread quality', score=0.4, weight=18, passed=False, detail='Spread only marginal', blocking=True),
            store._confidence_factor(key='rr_quality', label='RR floor', score=0.52, weight=12, passed=False, detail='RR 1.36 vs hard floor 1.60', blocking=True),
            store._confidence_factor(key='reclaim_quality', label='Reclaim quality', score=0.25, weight=18, passed=False, detail='Reclaim weak'),
            store._confidence_factor(key='micro_shift', label='Micro structure shift', score=0.18, weight=15, passed=False, detail='Shift kecil'),
            store._confidence_factor(key='vwap_reclaim', label='VWAP alignment', score=0.2, weight=10, passed=False, detail='VWAP jauh'),
            store._confidence_factor(key='adx_support', label='ADX support', score=0.22, weight=12, passed=False, detail='ADX belum bantu'),
        ],
    )

    engine = state['signal_engine']
    store._register_signal_scan(engine, strong_signal)
    store._register_signal_scan(engine, weak_signal)
    store._rebuild_signal_views(engine)

    sent_orders = []
    store.bridge.send_order = lambda **kwargs: sent_orders.append(kwargs) or {'ticket': 99, 'ok': True}
    store.build_supervised_strategy_plan = lambda **kwargs: {
        'symbol': state['symbol'],
        'side': kwargs['side'],
        'volume': kwargs['volume'],
        'sl': kwargs['signal']['sl'],
        'tp': kwargs['signal']['tp'],
        'comment': f"Src {kwargs['strategy_code']}",
        'execution_policy': {'ok': True},
    }

    store._refresh_auto_trading(state)

    report = {
        'strong_signal': {
            'status': strong_signal['status'],
            'confidence': strong_signal['context']['confidence']['score'],
            'passed_count': strong_signal['context']['confidence']['passed_count'],
            'factor_count': strong_signal['context']['confidence']['factor_count'],
            'has_reasons': bool(strong_signal['context']['confidence']['reasons']),
        },
        'weak_signal': {
            'status': weak_signal['status'],
            'confidence': weak_signal['context']['confidence']['score'],
            'guard_issues': weak_signal['guard_issues'],
            'has_multifactor_guard': any('multi_factor_validation:' in item for item in weak_signal['guard_issues']),
            'has_confidence_guard': any('confidence_below_threshold:' in item for item in weak_signal['guard_issues']),
        },
        'queue': {
            'size': len(state['signal_engine']['queue']),
            'latest_signal_id': state['signal_engine']['latest_signal_id'],
            'statuses': [item['status'] for item in state['signal_engine']['queue']],
        },
        'auto_trading': {
            'status': state['auto_trading']['status'],
            'last_signal_id': state['auto_trading']['last_signal_id'],
            'sent_orders': len(sent_orders),
            'executed_comment': sent_orders[0]['comment'] if sent_orders else None,
        },
    }

    assert strong_signal['status'] == 'ready'
    assert weak_signal['status'] == 'guarded'
    assert report['weak_signal']['has_multifactor_guard'] is True
    assert report['weak_signal']['has_confidence_guard'] is True
    assert report['auto_trading']['sent_orders'] == 1
    assert report['auto_trading']['status'] == 'executed'
finally:
    os.remove(temp_path)

print(json.dumps(report, indent=2))
