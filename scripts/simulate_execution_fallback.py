import json
import os
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
STATUS_PATH = os.path.join(DATA_DIR, "worker-status.json")
LOG_PATH = os.path.join(DATA_DIR, "bot-log.json")


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, payload):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


def main():
    status = read_json(STATUS_PATH, {"ok": True, "extra": {}})
    extra = status.get("extra", {}) if isinstance(status.get("extra"), dict) else {}
    sniper = extra.get("sniper", {}) if isinstance(extra.get("sniper"), dict) else {}

    sniper.update({
        "ok": True,
        "strategy": "Sniper Scalping aggressive",
        "signalMode": "aggressive",
        "decision": "BUY",
        "reason": "Execution fallback simulation active: aggressive signal with conservative execution",
        "execution": {
            "used": True,
            "executionMode": "conservative",
            "fallbackExecutionMode": "conservative",
            "fallbackUsed": True,
            "reason": "Conservative execution fallback due to non-premium signal quality",
        },
        "scores": {"buy_score": 7, "sell_score": 1, "confidence": "medium"},
        "filters": {"spread_ok": True, "volatility_ok": True, "atr_points": 4200, "body_ratio": 0.36, "min_score_to_trade": 6},
    })

    extra["sniper"] = sniper
    extra["strategyConfig"] = {
        "primary": "aggressive",
        "fallback": "conservative",
        "fallbackUsed": True,
        "activeMode": "conservative",
        "signalMode": "aggressive",
        "executionMode": "conservative",
    }
    status["ok"] = True
    status["status"] = "running"
    status["message"] = "Execution fallback simulation: conservative execution active"
    status["updatedAt"] = now_iso()
    status["extra"] = extra
    write_json(STATUS_PATH, status)

    logs = read_json(LOG_PATH, [])
    logs.append({
        "time": now_iso(),
        "type": "strategy",
        "message": "Conservative execution fallback used (simulation)",
        "extra": {
            "signalMode": "aggressive",
            "executionMode": "conservative",
            "decision": sniper.get("decision"),
            "reason": sniper.get("execution", {}).get("reason"),
            "simulation": True,
        },
    })
    logs = logs[-300:]
    write_json(LOG_PATH, logs)

    print(json.dumps({
        "ok": True,
        "message": "Execution fallback simulation written to worker-status and bot-log",
        "statusPath": STATUS_PATH,
        "logPath": LOG_PATH,
    }))


if __name__ == "__main__":
    main()
