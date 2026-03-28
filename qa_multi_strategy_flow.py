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


report = {}
store, temp_path = make_store()
try:
    state = store.state
    state['bot_status'] = 'RUNNING'
    state['environment'] = 'DEMO'
    state['mt5']['handshake_verified'] = True
    state['mt5']['symbol_profile'].update({'digits': 2, 'point': '0.01', 'requested_symbol': 'XAUUSD'})
    state['mt5']['tick'].update({'ask': 3005.0, 'bid': 3004.8, 'spread_points': 12})
    controls = state['operator_controls']
    controls['strategy_mode'] = 'multi_stack'
    controls['strategy_code'] = 'BREAKOUT_RETEST_ADX'
    controls['selected_strategy_codes'] = ['VWAP_PULLBACK_TREND', 'BREAKOUT_RETEST_ADX', 'LIQUIDITY_SWEEP_SCALP']
    controls['execution_policy'] = {
        'max_total_open_positions': 3,
        'max_positions_per_strategy': 1,
        'max_positions_per_symbol': 2,
        'opposite_signal_policy': 'block',
        'same_direction_stacking': False,
        'cooldown_seconds': 120,
    }
    store._refresh_operator_controls(state)
    store._refresh_runtime_summary(state)
    summary = state['runtime_summary']

    runtime_summary_checks = {
        'strategy_mode': summary.get('strategy_mode'),
        'selected_strategy_codes': summary.get('operator_controls', {}).get('selected_strategy_codes'),
        'effective_strategy_codes': summary.get('operator_controls', {}).get('effective_strategy_codes'),
        'execution_order': summary.get('execution_order'),
        'execution_policy': summary.get('execution_policy'),
        'active_strategy_count': summary.get('active_strategy_count'),
    }

    opposite_state = deepcopy(state)
    opposite_state['positions'] = [
        {'ticket': 1, 'symbol': 'XAUUSD', 'status': 'OPEN', 'side': 'SELL', 'strategy_code': 'VWAP_PULLBACK_TREND'},
    ]
    opposite_state['open_positions'] = 1
    opposite_check = store._evaluate_execution_policy(
        state=opposite_state,
        strategy_code='BREAKOUT_RETEST_ADX',
        side='BUY',
        symbol='XAUUSD',
        signal={'signal_id': 'sig_policy_1'},
    )

    same_direction_state = deepcopy(state)
    same_direction_state['positions'] = [
        {'ticket': 2, 'symbol': 'XAUUSD', 'status': 'OPEN', 'side': 'BUY', 'strategy_code': 'BREAKOUT_RETEST_ADX'},
    ]
    same_direction_state['open_positions'] = 1
    same_direction_check = store._evaluate_execution_policy(
        state=same_direction_state,
        strategy_code='VWAP_PULLBACK_TREND',
        side='BUY',
        symbol='XAUUSD',
        signal={'signal_id': 'sig_policy_2'},
    )

    cooldown_state = deepcopy(state)
    cooldown_state['auto_trading']['last_execution_at'] = app.iso_now()
    cooldown_check = store._evaluate_execution_policy(
        state=cooldown_state,
        strategy_code='LIQUIDITY_SWEEP_SCALP',
        side='BUY',
        symbol='XAUUSD',
        signal={'signal_id': 'sig_policy_3'},
    )

    signal = store._build_signal(
        strategy_code='BREAKOUT_RETEST_ADX',
        status='ready',
        reason='qa multi ready',
        direction='BUY',
        entry=3005.0,
        sl=3003.5,
        tp=3009.5,
        confidence=0.88,
        context={'bar_time': 1710000000},
        digits=2,
    )
    engine = state['signal_engine']
    store._record_policy_block(engine, signal, opposite_check)

    plan = store.build_supervised_strategy_plan(
        state=state,
        strategy_code='BREAKOUT_RETEST_ADX',
        side='BUY',
        volume=0.01,
        signal=signal,
    )

    with open('static/app.js', 'r', encoding='utf-8') as fh:
        dashboard_js = fh.read()
    with open('templates/dashboard.html', 'r', encoding='utf-8') as fh:
        dashboard_template = fh.read()

    report = {
        'runtime_summary': runtime_summary_checks,
        'policy_enforcement': {
            'opposite_direction_blocked': not opposite_check['ok'] and any('Opposite-direction' in issue for issue in opposite_check['issues']),
            'same_direction_stack_blocked': not same_direction_check['ok'] and any('Same-direction stacking blocked' in issue for issue in same_direction_check['issues']),
            'cooldown_blocked': not cooldown_check['ok'] and any('Cooldown active' in issue for issue in cooldown_check['issues']),
        },
        'attribution': {
            'plan_source_strategy': plan.get('source_strategy_code'),
            'plan_comment_has_strategy': 'BREAKOUT_RETEST_ADX' in (plan.get('comment') or ''),
            'signal_strategy_code': signal.get('strategy_code'),
        },
        'auditability': {
            'policy_block_recorded': bool(signal.get('last_policy_block')),
            'policy_block_history_event': any(item.get('event') == 'policy_blocked' for item in engine.get('history', [])),
            'policy_block_keeps_limits': bool((signal.get('last_policy_block') or {}).get('limits')),
        },
        'ui': {
            'operator_config_multi_mode': 'Selected multi-strategy stack' in dashboard_js,
            'operator_config_multi_select': 'selected_strategy_codes' in dashboard_js,
            'operator_config_policy_fields': 'max_total_open_positions' in dashboard_js and 'same_direction_stacking' in dashboard_js,
            'dashboard_policy_card': 'Execution policy' in dashboard_template,
        },
    }
finally:
    os.remove(temp_path)

print(json.dumps(report, indent=2, default=str))
