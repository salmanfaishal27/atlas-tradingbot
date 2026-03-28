from __future__ import annotations

import os
import tempfile
from copy import deepcopy
import importlib

import app
n = importlib.reload(app)


def make_store():
    fd, temp_path = tempfile.mkstemp(suffix='.json')
    os.close(fd)
    with open(temp_path, 'w', encoding='utf-8') as fh:
        fh.write('{}')
    store = app.StateStore(app.Path(temp_path))
    store.state = deepcopy(app.DEFAULT_STATE)
    return store, temp_path


def build_rows(*, start_ts: int) -> list[dict]:
    rows = []
    price = 3000.0
    for i in range(80):
        rows.append({
            'time': start_ts + (i * 300),
            'open': price,
            'high': price + 1.4,
            'low': price - 1.0,
            'close': price + 0.4,
            'tick_volume': 10,
        })
        price += 0.15
    rows[-1] = {
        'time': start_ts + (79 * 300),
        'open': 3010.0,
        'high': 3017.0,
        'low': 3011.5,
        'close': 3016.0,
        'tick_volume': 12,
    }
    return rows


report = {}
store, temp_path = make_store()
try:
    state = store.state
    state['bot_status'] = 'RUNNING'
    state['mt5']['handshake_verified'] = True
    state['mt5']['symbol_profile'].update({'digits': 2, 'point': '0.01'})
    state['mt5']['tick'].update({'ask': 3016.2, 'bid': 3016.0, 'spread_points': 12})
    state['risk_profile']['session_filter'] = ['London', 'New York']
    state['risk_profile']['spread_guard_pts'] = 25

    # 02:00 UTC -> Asia only, should be guarded.
    asia_rows = build_rows(start_ts=1711584000)
    store._adx_series = lambda rows, period=14: [15.0] * (len(rows) - 2) + [24.0, 29.0]
    guarded_signal = store._evaluate_breakout_retest_adx(
        rows=asia_rows,
        tick=state['mt5']['tick'],
        profile=state['mt5']['symbol_profile'],
        spread_guard=25,
    )

    blocked = None
    try:
        store.build_supervised_strategy_plan(
            state=state,
            strategy_code='BREAKOUT_RETEST_ADX',
            side='BUY',
            volume=0.01,
            signal=guarded_signal,
        )
    except app.HTTPException as exc:
        blocked = str(exc.detail)

    # 13:00 UTC -> London + New York overlap, should be allowed.
    overlap_rows = build_rows(start_ts=1711623600)
    allowed_signal = store._evaluate_breakout_retest_adx(
        rows=overlap_rows,
        tick=state['mt5']['tick'],
        profile=state['mt5']['symbol_profile'],
        spread_guard=25,
    )

    store.bridge.validate_order_request = lambda **kwargs: {'ok': True, 'status': 'guarded', 'request': kwargs}
    plan = store.build_supervised_strategy_plan(
        state=state,
        strategy_code='BREAKOUT_RETEST_ADX',
        side='BUY',
        volume=0.01,
        signal=allowed_signal,
    )

    report = {
        'guarded_signal_status': guarded_signal['status'],
        'guarded_has_session_issue': any('session_filter:' in item for item in guarded_signal.get('guard_issues', [])),
        'guarded_reason_mentions_session': 'sesi' in guarded_signal.get('reason', '').lower(),
        'blocked_plan_message': blocked,
        'allowed_signal_status': allowed_signal['status'],
        'allowed_session_label': allowed_signal.get('context', {}).get('session_context', {}).get('label'),
        'allowed_plan_session_ok': plan['guards']['session_context']['allowed'],
        'allowed_plan_session_label': plan['guards']['session_context']['label'],
    }
finally:
    os.remove(temp_path)

print(report)
