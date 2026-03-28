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


def build_sideways_rows(*, start_ts: int) -> list[dict]:
    rows = []
    price = 3000.0
    for i in range(80):
        wiggle = 0.22 if i % 2 == 0 else -0.19
        close = price + wiggle
        rows.append({
            'time': start_ts + (i * 300),
            'open': price,
            'high': max(price, close) + 0.35,
            'low': min(price, close) - 0.33,
            'close': close,
            'tick_volume': 10,
        })
        price += 0.03 if i % 3 else -0.02
    rows[-1] = {
        'time': start_ts + (79 * 300),
        'open': 3001.0,
        'high': 3003.1,
        'low': 3000.8,
        'close': 3002.9,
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
    state['mt5']['tick'].update({'ask': 3003.1, 'bid': 3002.9, 'spread_points': 8})
    state['risk_profile']['session_filter'] = ['London', 'New York']
    state['risk_profile']['market_regime_guard'] = True
    state['risk_profile']['regime_min_trend_score'] = 0.58

    rows = build_sideways_rows(start_ts=1711623600)
    store._adx_series = lambda rows, period=14: [13.5] * (len(rows) - 2) + [14.2, 14.6]
    signal = store._evaluate_breakout_retest_adx(
        rows=rows,
        tick=state['mt5']['tick'],
        profile=state['mt5']['symbol_profile'],
        spread_guard=25,
    )

    report = {
        'status': signal['status'],
        'guard_issues': signal['guard_issues'],
        'reason': signal['reason'],
        'regime_label': signal['context']['market_regime']['label'],
        'trend_score': signal['context']['market_regime']['trend_score'],
    }

    assert signal['status'] == 'waiting'
    assert any('market_regime:' in item for item in signal['guard_issues'])
    assert signal['context']['market_regime']['label'] in {'range', 'mixed'}
finally:
    os.remove(temp_path)

print(json.dumps(report, indent=2))
