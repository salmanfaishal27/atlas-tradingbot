import json
from types import SimpleNamespace

import sniper_logic


class FakeMT5:
    TIMEFRAME_M1 = 1
    TIMEFRAME_M5 = 5
    TIMEFRAME_M15 = 15

    def __init__(self, rates_m1, rates_m5, rates_m15, tick, symbol_info):
        self._rates = {
            self.TIMEFRAME_M1: rates_m1,
            self.TIMEFRAME_M5: rates_m5,
            self.TIMEFRAME_M15: rates_m15,
        }
        self._tick = tick
        self._symbol_info = symbol_info

    def copy_rates_from_pos(self, symbol_name, timeframe, start_pos, count):
        return self._rates.get(timeframe)

    def symbol_info_tick(self, symbol_name):
        return self._tick

    def symbol_info(self, symbol_name):
        return self._symbol_info


def build_candle(ts, o, h, l, c):
    return [ts, o, h, l, c, 0, 0, 0]


def make_dataset():
    point = 0.001
    base_time = 1775109600  # 2026-04-01 06:00 UTC approx, inside scalp session

    m15 = []
    price = 4600.0
    for i in range(60):
        o = price
        c = price + 3.2
        h = c + 1.4
        l = o - 0.8
        m15.append(build_candle(base_time + i * 900, round(o, 3), round(h, 3), round(l, 3), round(c, 3)))
        price += 2.0

    m5 = []
    price = 4680.0
    for i in range(70):
        ts = base_time + i * 300
        if i < 64:
            o = price
            c = price + 1.8
            h = c + 1.1
            l = o - 1.0
            price += 1.2
        elif i == 64:
            o = price
            c = price + 2.0
            h = c + 1.0
            l = o - 0.8
            price += 1.5
        elif i == 65:
            o = price
            c = price + 2.2
            h = c + 1.2
            l = o - 0.9
            price += 1.6
        elif i == 66:
            o = price
            c = price + 2.0
            h = c + 1.0
            l = o - 0.8
            price += 1.4
        elif i == 67:
            # breakout candle: enough for aggressive, below conservative body threshold
            o = price + 0.2
            c = price + 1.65
            h = price + 2.8
            l = price - 0.1
            price += 1.5
        elif i == 68:
            o = price
            c = price + 0.6
            h = c + 0.4
            l = o - 0.3
            price += 0.4
        else:
            o = price
            c = price + 0.4
            h = c + 0.3
            l = o - 0.2
        m5.append(build_candle(ts, round(o, 3), round(h, 3), round(l, 3), round(c, 3)))

    m1 = []
    price = 4765.0
    for i in range(140):
        ts = base_time + i * 60
        if i < 136:
            o = price
            c = price + 0.08
            h = c + 0.04
            l = o - 0.03
            price += 0.05
        elif i == 136:
            o = price
            c = price + 0.12
            h = c + 0.05
            l = o - 0.03
            price += 0.08
        elif i == 137:
            prev_high = price + 0.02
            o = price + 0.01
            c = prev_high + 0.02
            h = c + 0.03
            l = o - 0.02
            price = c
        else:
            o = price
            c = price + 0.05
            h = c + 0.03
            l = o - 0.02
            price += 0.03
        m1.append(build_candle(ts, round(o, 3), round(h, 3), round(l, 3), round(c, 3)))

    tick = SimpleNamespace(bid=round(price, 3), ask=round(price + 0.395, 3))
    symbol_info = SimpleNamespace(point=point)
    return m1, m5, m15, tick, symbol_info


def main():
    m1, m5, m15, tick, symbol_info = make_dataset()
    fake_mt5 = FakeMT5(m1, m5, m15, tick, symbol_info)

    primary = sniper_logic._evaluate_with_preset(fake_mt5, "XAUUSDm", "aggressive")
    fallback = sniper_logic._evaluate_with_preset(fake_mt5, "XAUUSDm", "conservative")
    combined = sniper_logic.evaluate_sniper(fake_mt5, "XAUUSDm", mode="aggressive", fallback_mode="conservative")

    payload = {
        "ok": True,
        "primary": {
            "mode": primary.get("mode"),
            "decision": primary.get("decision"),
            "reason": primary.get("reason"),
            "scores": primary.get("scores"),
            "filters": primary.get("filters"),
        },
        "fallback": {
            "mode": fallback.get("mode"),
            "decision": fallback.get("decision"),
            "reason": fallback.get("reason"),
            "scores": fallback.get("scores"),
            "filters": fallback.get("filters"),
        },
        "combined": {
            "mode": combined.get("mode"),
            "decision": combined.get("decision"),
            "reason": combined.get("reason"),
            "fallback": combined.get("fallback"),
            "strategy": combined.get("strategy"),
        },
    }
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
