import json
import os
import urllib.request

KEY = os.environ.get("DEEPSEEK_API_KEY", "")
if not KEY:
    raise SystemExit("no key in env")

req = urllib.request.Request(
    "https://api.deepseek.com/chat/completions",
    data=json.dumps({
        "model": "deepseek-chat",
        "messages": [{"role": "user", "content": "只回复两个字：可用"}],
        "max_tokens": 10,
        "stream": False,
    }).encode(),
    headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"},
    method="POST",
)
try:
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.loads(r.read())
    print("status: OK")
    print("model:", body.get("model"))
    print("reply:", body["choices"][0]["message"]["content"])
    print("usage:", body.get("usage"))
except urllib.error.HTTPError as e:
    print("HTTPError", e.code, e.read().decode()[:300])
except Exception as e:
    print("ERR", type(e).__name__, str(e)[:300])
