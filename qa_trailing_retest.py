from copy import deepcopy
import json
import app

app.ORDER_EXECUTION_ENABLED = True

store = app.StateStore(app.STATE_FILE)

# Keep runtime isolated
store.add_log = lambda msg: None
store._fetch_atr = lambda **kwargs: 2.0

class FakeBridge:
    def __init__(self):
        self.calls = []
        self.fail = False
    def move_position_sltp(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise app.HTTPException(status_code=409, detail={"message": "Broker rejected SL/TP stops."})
        return {"broker": {"retcode": 10009, "message": "Done"}, "after": {"sl": kwargs.get('sl'), "tp": None}}

fake = FakeBridge()
store.bridge = fake

base = deepcopy(app.DEFAULT_STATE)
base['bot_status'] = 'RUNNING'
base['symbol'] = 'XAUUSD'
base['mt5']['handshake_verified'] = True
base['mt5']['order_execution_enabled'] = True
base['mt5']['symbol_profile']['point'] = '0.01'
base['mt5']['symbol_profile']['digits'] = 2
base['mt5']['trailing']['enabled'] = True
base['mt5']['trailing']['min_step_points'] = 25.0
base['mt5']['trailing']['min_update_seconds'] = 15.0
base['mt5']['trailing']['cycle_seconds'] = 5.0

results = {}

def run_case(name, state):
    fake.calls.clear()
    store._refresh_trailing_runtime(state)
    results[name] = {
        'calls': deepcopy(fake.calls),
        'trailing': deepcopy(state['mt5']['trailing']),
        'positions': deepcopy(state['positions']),
    }

# 1 BUY forward move anchored to initial SL, not current moving SL
s1 = deepcopy(base)
s1['positions'] = [{
    'ticket':'1','side':'BUY','entry':100.0,'current':104.0,'sl':100.5,'profit':4.0,'status':'OPEN','symbol':'XAUUSD'
}]
s1['mt5']['trailing']['tickets'] = {'1': {'initial_sl': 98.0, 'last_observed_sl': 100.5}}
run_case('buy_anchor_initial_risk', s1)

# 2 SELL forward move
s2 = deepcopy(base)
s2['positions'] = [{
    'ticket':'2','side':'SELL','entry':100.0,'current':96.0,'sl':102.0,'profit':4.0,'status':'OPEN','symbol':'XAUUSD'
}]
run_case('sell_forward', s2)

# 3 no-op when candidate worse than current
s3 = deepcopy(base)
s3['positions'] = [{
    'ticket':'3','side':'BUY','entry':100.0,'current':104.0,'sl':103.8,'profit':4.0,'status':'OPEN','symbol':'XAUUSD'
}]
run_case('inactive_existing_better', s3)

# 4 anti-spam cooldown
s4 = deepcopy(base)
s4['positions'] = [{
    'ticket':'4','side':'BUY','entry':100.0,'current':104.0,'sl':98.0,'profit':4.0,'status':'OPEN','symbol':'XAUUSD'
}]
s4['mt5']['trailing']['tickets'] = {'4': {'initial_sl': 98.0, 'last_observed_sl': 98.0, 'last_sent_at_ts': app.now_local().timestamp()}}
run_case('cooldown', s4)

# 5 preview honest when execution not live
s5 = deepcopy(base)
s5['bot_status'] = 'ARMED'
s5['positions'] = [{
    'ticket':'5','side':'BUY','entry':100.0,'current':104.0,'sl':98.0,'profit':4.0,'status':'OPEN','symbol':'XAUUSD'
}]
run_case('preview_only', s5)

# 6 failure reporting
s6 = deepcopy(base)
s6['positions'] = [{
    'ticket':'6','side':'BUY','entry':100.0,'current':104.0,'sl':98.0,'profit':4.0,'status':'OPEN','symbol':'XAUUSD'
}]
fake.fail = True
run_case('modify_failed', s6)
fake.fail = False

# 7 manual override detection
s7 = deepcopy(base)
s7['positions'] = [{
    'ticket':'7','side':'BUY','entry':100.0,'current':104.0,'sl':101.4,'profit':4.0,'status':'OPEN','symbol':'XAUUSD'
}]
s7['mt5']['trailing']['tickets'] = {'7': {'initial_sl': 98.0, 'last_observed_sl': 100.2, 'last_sent_sl': 100.0}}
run_case('manual_override', s7)

# 8 cadence scheduling avoids over-triggering between cycles
s8 = deepcopy(base)
s8['positions'] = [{
    'ticket':'8','side':'BUY','entry':100.0,'current':104.0,'sl':98.0,'profit':4.0,'status':'OPEN','symbol':'XAUUSD'
}]
now_ts = app.now_local().timestamp()
s8['mt5']['trailing']['last_eval_ts'] = now_ts
s8['mt5']['trailing']['last_atr'] = 2.0
run_case('scheduled_cadence', s8)

summary = {
    'assertions': {
        'buy_anchor_initial_risk_moves': results['buy_anchor_initial_risk']['calls'][0]['sl'] == 101.0,
        'buy_anchor_initial_risk_keeps_anchor': results['buy_anchor_initial_risk']['trailing']['tickets']['1']['initial_sl'] == 98.0,
        'sell_forward_moves': results['sell_forward']['calls'][0]['sl'] == 99.0,
        'inactive_existing_better': results['inactive_existing_better']['trailing']['tickets']['3']['status'] == 'inactive',
        'cooldown_status': results['cooldown']['trailing']['tickets']['4']['status'] == 'cooldown',
        'preview_status': results['preview_only']['trailing']['tickets']['5']['status'] == 'preview',
        'failed_status': results['modify_failed']['trailing']['tickets']['6']['status'] == 'failed',
        'manual_status': results['manual_override']['trailing']['tickets']['7']['status'] == 'manual',
        'scheduled_status': results['scheduled_cadence']['trailing']['tickets']['8']['status'] == 'scheduled',
        'scheduled_no_broker_call': len(results['scheduled_cadence']['calls']) == 0,
    },
    'results': results,
}

print(json.dumps(summary, indent=2, default=str))
