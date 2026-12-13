import json
import time
import urllib.request

BASE = "http://127.0.0.1:8090"


def post(path, payload):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        BASE + path, data=data, headers={"Content-Type": "application/json"}
    )
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=120) as r:
        body = json.loads(r.read().decode("utf-8"))
    return body, round((time.time() - t0) * 1000)


def sse(question, topk=4):
    url = f"{BASE}/api/ai/qa/stream?question={urllib.parse.quote(question)}&topK={topk}"
    events, text = [], ""
    with urllib.request.urlopen(url, timeout=120) as r:
        event = None
        for raw in r:
            line = raw.decode("utf-8").rstrip("\n")
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                payload = json.loads(line[6:])
                events.append(event)
                if event == "delta":
                    text += payload.get("text", "")
            elif line == "":
                event = None
    return events, text


if __name__ == "__main__":
    out = {}

    body, ms = post("/api/ai/qa", {"question": "报销单超过30天还能报销吗？"})
    out["qa_hit"] = {"ms": ms, **body["data"]}

    body, ms = post("/api/ai/qa", {"question": "公司年会在哪个酒店办？"})
    out["qa_miss"] = {"ms": ms, **body["data"]}

    events, text = sse("退款审核通过后多久到账？")
    out["qa_stream"] = {"events": events, "text": text}

    print(json.dumps(out, ensure_ascii=False, indent=2))
