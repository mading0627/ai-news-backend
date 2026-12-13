import json
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8090"


def post(path, payload):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        BASE + path, data=data, headers={"Content-Type": "application/json"}
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.loads(r.read().decode("utf-8")), round((time.time() - t0) * 1000)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')}") from e


if __name__ == "__main__":
    out = {}
    ticket = "我买的耳机用了20天，右耳没声音了，拆封了还能退吗？订单号 A20261201。"

    started, ms = post("/api/ai/ticket", {"text": ticket})
    out["start"] = {"ms": ms, **started["data"]}
    tid = started["data"]["threadId"]

    revised, ms = post(
        "/api/ai/ticket/decision",
        {"threadId": tid, "decision": "revise", "feedback": "太生硬了，加一句道歉，并说明可以走保修换新。"},
    )
    out["revise"] = {"ms": ms, **revised["data"]}

    final, ms = post(
        "/api/ai/ticket/decision",
        {"threadId": tid, "decision": "approve"},
    )
    out["approve"] = {"ms": ms, **final["data"]}

    print(json.dumps(out, ensure_ascii=False, indent=2))
