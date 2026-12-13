"""AI 结果缓存 + 调用成本统计，复用项目已有的 Redis 连接。"""

import hashlib
import json
from datetime import date

from config.cache_conf import get_cache, set_cache
from ai.config import SUMMARY_TTL


def _digest(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def summary_key(content: str, news_id: int | None = None) -> str:
    """同一篇文章内容不变，缓存命中；内容变了 key 自动变。"""
    if news_id is not None:
        return f"ai:summary:{news_id}:{_digest(content)}"
    return f"ai:summary:raw:{_digest(content)}"


async def get_summary(key: str):
    raw = await get_cache(key)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None


async def set_summary(key: str, value: dict, ttl: int = SUMMARY_TTL):
    await set_cache(key, value, ttl)


async def record_usage(usage, cost: float, latency_ms: int):
    """把每次调用的 token 与成本累加到当天，便于 /api/ai/stats 查看。"""
    from config.cache_conf import redis_client

    today = f"ai:cost:{date.today().isoformat()}"
    try:
        await redis_client.hincrby(today, "calls", 1)
        await redis_client.hincrby(today, "prompt_tokens", int(getattr(usage, "prompt_tokens", 0) or 0))
        await redis_client.hincrby(today, "completion_tokens", int(getattr(usage, "completion_tokens", 0) or 0))
        await redis_client.hincrbyfloat(today, "cost_yuan", float(cost))
        await redis_client.hincrby(today, "latency_ms", int(latency_ms))
        await redis_client.expire(today, 60 * 60 * 24 * 30)
    except Exception as e:  # 统计失败不能影响主流程
        print(f"记录调用成本失败：{e}")


async def get_usage(day: str | None = None) -> dict:
    from config.cache_conf import redis_client

    day = day or date.today().isoformat()
    key = f"ai:cost:{day}"
    try:
        data = await redis_client.hgetall(key)
    except Exception as e:
        return {"error": str(e)}
    calls = int(data.get("calls", 0) or 0)
    latency = int(data.get("latency_ms", 0) or 0)
    return {
        "day": day,
        "calls": calls,
        "promptTokens": int(data.get("prompt_tokens", 0) or 0),
        "completionTokens": int(data.get("completion_tokens", 0) or 0),
        "costYuan": round(float(data.get("cost_yuan", 0) or 0), 6),
        "avgLatencyMs": round(latency / calls, 1) if calls else 0,
    }
