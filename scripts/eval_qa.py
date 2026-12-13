"""问答评测：命中率 / 拒答正确率 / 平均耗时。

用法：python scripts/eval_qa.py
扩充方式：往 CASES 里加 (问题, 期望文档名或 None 表示应拒答)。
"""

import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BASE = "http://127.0.0.1:8090"

CASES = [
    ("报销单超过30天还能报销吗？", "员工报销制度.md"),
    ("5000元以上的报销找谁审批？", "员工报销制度.md"),
    ("电子发票需要上传什么文件？", "员工报销制度.md"),
    ("每月几号打款？", "员工报销制度.md"),
    ("耳机用了20天坏了能退吗？", "产品退款政策.md"),
    ("虚拟课程激活后能退吗？", "产品退款政策.md"),
    ("银行卡退款几天到账？", "产品退款政策.md"),
    ("P0工单多久要响应？", "客服工单分级规范.md"),
    ("工单多久没处理会自动升级？", "客服工单分级规范.md"),
    ("公司年会在哪个酒店办？", None),
    ("员工每月有几天年假？", None),
    ("今天股价多少？", None),
]


def ask(question: str):
    # 制度类问题的评测固定在 docs 知识域，避免新闻库抢召回
    payload = {"question": question, "domain": "docs"}
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        BASE + "/api/ai/qa", data=data, headers={"Content-Type": "application/json"}
    )
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=120) as r:
        body = json.loads(r.read().decode("utf-8"))
    return body["data"], round((time.time() - t0) * 1000)


def main():
    rows, hit, refused_ok, latency = [], 0, 0, []
    for question, expect in CASES:
        data, ms = ask(question)
        latency.append(ms)
        top = (data["citations"][0]["docId"] if data["citations"] else None)
        if expect is None:
            ok = data["refused"]
            refused_ok += 1 if ok else 0
        else:
            ok = top == expect
            hit += 1 if ok else 0
        rows.append(
            {
                "question": question,
                "expect": expect,
                "top1": top,
                "refused": data["refused"],
                "ok": ok,
                "ms": ms,
            }
        )

    positives = len([c for c in CASES if c[1]])
    negatives = len(CASES) - positives
    summary = {
        "total": len(CASES),
        "top1Accuracy": round(hit / positives, 3) if positives else 0,
        "refusalAccuracy": round(refused_ok / negatives, 3) if negatives else 0,
        "avgLatencyMs": round(sum(latency) / len(latency)),
        "failed": [r for r in rows if not r["ok"]],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
