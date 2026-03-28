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
    state['mt5']['handshake_verified'] = True
    state['mt5']['symbol_profile'].update({'digits': 2, 'point': '0.01'})
    state['mt5']['tick'].update({'ask': 3010.2, 'bid': 3010.0, 'spread_points': 9})
    state['risk_profile']['news_guard'] = True
    state['risk_profile']['news_blackout_minutes_before'] = 20
    state['risk_profile']['news_blackout_minutes_after'] = 20
    state['risk_profile']['news_events'] = [
        {
            'title': 'US CPI',
            'starts_at': '2026-03-28T13:10:00+00:00',
            'impact': 'high',
            'currency': 'USD',
            'enabled': True,
        }
    ]

    news_context = store._news_guard_context(state, signal_time=app.datetime.fromisoformat('2026-03-28T13:00:00+00:00').astimezone(app.LOCAL_TZ))
    strong_signal = store._apply_confidence_gate(
        strategy_code='VWAP_PULLBACK_TREND',
        direction='BUY',
        entry=3010.2,
        sl=3008.9,
        tp=3013.0,
        digits=2,
        reason='QA trend setup near CPI.',
        guard_issues=['news_event_guard'],
        context={
            'session_context': {'label': 'London + New York', 'allowed': True, 'configured_sessions': ['London', 'New York']},
            'market_regime': {'label': 'trend', 'trend_score': 0.74, 'range_score': 0.18},
            'news_guard': news_context,
        },
        factors=[
            store._confidence_factor(key='session_quality', label='Session quality', score=1.0, weight=15, passed=True, detail='London allowed', blocking=True),
            store._confidence_factor(key='spread_quality', label='Spread quality', score=0.9, weight=15, passed=True, detail='9 pts vs 25 pts guard', blocking=True),
            store._confidence_factor(key='market_regime', label='Market regime', score=0.74, weight=12, passed=True, detail='Regime trend; trend score 0.74 vs floor 0.58', blocking=True),
            store._confidence_factor(key='news_guard', label='News guard', score=0.0, weight=10, passed=False, detail=news_context['reason'], blocking=True),
            store._confidence_factor(key='rr_quality', label='RR floor', score=1.0, weight=15, passed=True, detail='RR 2.15 vs hard floor 1.90', blocking=True),
            store._confidence_factor(key='trend_alignment', label='Trend alignment', score=0.88, weight=18, passed=True, detail='Trend aligned'),
            store._confidence_factor(key='pullback_quality', label='Pullback quality', score=0.82, weight=17, passed=True, detail='Pullback healthy'),
            store._confidence_factor(key='continuation_trigger', label='Continuation trigger', score=0.66, weight=10, passed=True, detail='Continuation present'),
            store._confidence_factor(key='adx_strength', label='ADX strength', score=0.75, weight=10, passed=True, detail='ADX rising'),
        ],
    )

    blocked = None
    try:
        store.build_supervised_strategy_plan(
            state=state,
            strategy_code='VWAP_PULLBACK_TREND',
            side='BUY',
            volume=0.01,
            signal=strong_signal,
        )
    except app.HTTPException as exc:
        blocked = str(exc.detail)

    report = {
        'news_allowed': news_context['allowed'],
        'news_reason': news_context['reason'],
        'signal_status': strong_signal['status'],
        'guard_issues': strong_signal['guard_issues'],
        'blocked_plan_message': blocked,
    }

    assert news_context['allowed'] is False
    assert strong_signal['status'] == 'guarded'
    assert 'news_event_guard' in strong_signal['guard_issues']
    assert blocked and ('news' in blocked.lower() or 'news_event_guard' in blocked.lower())
finally:
    os.remove(temp_path)

print(json.dumps(report, indent=2))
