"""端到端冒烟：真实 MySQL 数据 + AI 三个模块。全部走 HTTP，模拟前端调用。"""

import json
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8090"
RESULT = {}


def req(method, path, payload=None, timeout=180):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    r = urllib.request.Request(
        BASE + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"_http": e.code, "_body": e.read().decode("utf-8", "replace")}, 0
    return body, round((time.time() - t0) * 1000)


def check(name, cond, detail=""):
    RESULT[name] = {"ok": bool(cond), "detail": detail}


# ---- 1. 原有业务接口（确认改造没破坏） ----
cat, ms = req("GET", "/api/news/categories")
check("news.categories", cat.get("code") == 200 and len(cat.get("data") or []) >= 1,
      f"{len(cat.get('data') or [])} categories, {ms}ms")

lst, ms = req("GET", "/api/news/list?page=1&pageSize=5&categoryId=1")
rows = (lst.get("data") or {}).get("list") or (lst.get("data") or [])
check("news.list", len(rows) >= 1, f"{len(rows)} rows, {ms}ms")

detail, ms = req("GET", "/api/news/detail?id=1")
check("news.detail", (detail.get("data") or {}).get("title") is not None, f"{ms}ms")

# ---- 2. 摘要：真实 newsId，无缓存 ----
sum1, ms = req("POST", "/api/ai/summary", {"newsId": 1, "forceRefresh": True})
d1 = sum1.get("data") or {}
check("ai.summary.db", sum1.get("code") == 200 and len(d1.get("keyPoints") or []) >= 1,
      f"{ms}ms, cost={d1.get('costYuan')}, cacheHit={d1.get('cached')}")

sum2, ms2 = req("POST", "/api/ai/summary", {"newsId": 1})
check("ai.summary.cache", (sum2.get("data") or {}).get("cached") is True, f"{ms2}ms")

# ---- 3. 索引真实新闻 ----
idx, ms = req("POST", "/api/ai/index?source=news")
check("ai.index.db", idx.get("code") == 200 and (idx.get("data") or {}).get("chunks", 0) > 0,
      f"{ms}ms, {idx.get('data')}")

# ---- 4. 问答：问刚索引的新闻 ----
qa, ms = req("POST", "/api/ai/qa", {"question": "2024年新年贺词的新闻讲了什么？"})
d = qa.get("data") or {}
check("ai.qa.news", qa.get("code") == 200 and bool(d.get("answer")),
      f"{ms}ms, refused={d.get('refused')}, citations={len(d.get('citations') or [])}, "
      f"answer={str(d.get('answer'))[:60]}")

# ---- 5. 工单 Agent ----
t, ms = req("POST", "/api/ai/ticket", {"text": "我订单支付了两次，钱被扣了两遍，很急！"})
td = t.get("data") or {}
check("ai.ticket.start", t.get("code") == 200 and td.get("status") == "pending_review",
      f"{ms}ms, priority={td.get('priority')}, category={td.get('category')}")
if td.get("threadId"):
    fin, ms = req("POST", "/api/ai/ticket/decision", {"threadId": td["threadId"], "decision": "approve"})
    check("ai.ticket.approve", (fin.get("data") or {}).get("status") == "approved", f"{ms}ms")

# ---- 6. 成本账本 ----
st, ms = req("GET", "/api/ai/stats")
sd = st.get("data") or {}
check("ai.stats", st.get("code") == 200 and sd.get("calls", 0) > 0, f"{ms}ms, {sd}")

print(json.dumps(RESULT, ensure_ascii=False, indent=2))
failed = [k for k, v in RESULT.items() if not v["ok"]]
print("FAILED:", failed if failed else "none")
