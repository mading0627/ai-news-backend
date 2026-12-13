import json
import time
import urllib.request

BASE = "http://127.0.0.1:8090"


def post(path, payload):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read().decode("utf-8"))


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


article = {
    "title": "AI 应用开发岗位需求变化",
    "content": (
        "今年 AI 应用开发岗位的需求从“会调 API”转向“能把模型接进业务系统”。"
        "企业更关注候选人是否处理过检索质量、超时降级、成本控制这些工程问题，"
        "而不只是会写提示词。招聘方表示，能说清楚一次线上事故的候选人，"
        "通过率明显更高。"
    ),
}

t0 = time.perf_counter()
first = post("/api/ai/summary", article)
t1 = time.perf_counter()
second = post("/api/ai/summary", article)
t2 = time.perf_counter()

print("== 第一次（调用模型）==")
print(json.dumps(first, ensure_ascii=False, indent=2))
print(f"耗时 {int((t1 - t0) * 1000)} ms")

print("\n== 第二次（应命中缓存）==")
print("message:", second["message"], "| cached:", second["data"].get("cached"))
print(f"耗时 {int((t2 - t1) * 1000)} ms")

print("\n== 今日统计 ==")
print(json.dumps(get("/api/ai/stats")["data"], ensure_ascii=False, indent=2))
