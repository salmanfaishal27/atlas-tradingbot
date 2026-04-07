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
        "strategy": "Sniper Scalping conservative",
        "mode": "conservative",
        "decision": sniper.get("decision") or "BUY",
        "reason": "Fallback simulation active: conservative signal used after aggressive no-trade",
        "fallback": {
            "used": True,
            "primary_mode": "aggressive",
            "mode": "conservative",
        },
    })

    extra["sniper"] = sniper
    extra["strategyConfig"] = {
        "primary": "aggressive",
        "fallback": "conservative",
        "fallbackUsed": True,
        "activeMode": "conservative",
    }
    status["ok"] = True
    status["status"] = "running"
    status["message"] = "Fallback simulation: conservative signal active"
    status["updatedAt"] = now_iso()
    status["extra"] = extra
    write_json(STATUS_PATH, status)

    logs = read_json(LOG_PATH, [])
    logs.append({
        "time": now_iso(),
        "type": "strategy",
        "message": "Fallback strategy used: conservative (simulation)",
        "extra": {
            "primary": "aggressive",
            "fallback": "conservative",
            "decision": sniper.get("decision"),
            "reason": sniper.get("reason"),
            "simulation": True,
        },
    })
    logs = logs[-300:]
    write_json(LOG_PATH, logs)

    print(json.dumps({
        "ok": True,
        "message": "Fallback-used simulation written to worker-status and bot-log",
        "statusPath": STATUS_PATH,
        "logPath": LOG_PATH,
    }))


if __name__ == "__main__":
    main()
