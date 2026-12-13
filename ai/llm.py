"""DeepSeek 客户端封装：统一超时、重试、用量统计与流式输出。"""

import asyncio
import time

from openai import AsyncOpenAI

from ai.cache import record_usage
from ai.config import (
    DEEPSEEK_API_KEY,
    DEEPSEEK_BASE_URL,
    LLM_MAX_RETRIES,
    LLM_TIMEOUT,
    MODEL_CHAT,
    estimate_cost,
)

_client: AsyncOpenAI | None = None


class LLMUnavailable(RuntimeError):
    """模型不可用（没配 key、超时、上游报错），由路由层转成降级响应。"""


def get_client() -> AsyncOpenAI:
    global _client
    if not DEEPSEEK_API_KEY:
        raise LLMUnavailable("未配置 DEEPSEEK_API_KEY")
    if _client is None:
        _client = AsyncOpenAI(
            api_key=DEEPSEEK_API_KEY,
            base_url=DEEPSEEK_BASE_URL,
            timeout=LLM_TIMEOUT,
            max_retries=LLM_MAX_RETRIES,
        )
    return _client


def _usage_dict(usage) -> dict:
    if usage is None:
        return {"promptTokens": 0, "completionTokens": 0, "totalTokens": 0, "cachedTokens": 0}
    return {
        "promptTokens": getattr(usage, "prompt_tokens", 0) or 0,
        "completionTokens": getattr(usage, "completion_tokens", 0) or 0,
        "totalTokens": getattr(usage, "total_tokens", 0) or 0,
        "cachedTokens": getattr(usage, "prompt_cache_hit_tokens", 0) or 0,
    }


async def chat(
    messages: list[dict],
    *,
    temperature: float = 0.3,
    max_tokens: int = 800,
    model: str | None = None,
) -> dict:
    """一次性返回：{"text", "usage", "cost", "latencyMs"}。"""
    started = time.perf_counter()
    try:
        resp = await get_client().chat.completions.create(
            model=model or MODEL_CHAT,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
    except Exception as e:
        raise LLMUnavailable(f"{type(e).__name__}: {e}") from e

    latency_ms = int((time.perf_counter() - started) * 1000)
    usage = resp.usage
    cost = estimate_cost(usage)
    await record_usage(usage, cost, latency_ms)
    return {
        "text": (resp.choices[0].message.content or "").strip(),
        "usage": _usage_dict(usage),
        "cost": round(cost, 6),
        "latencyMs": latency_ms,
    }


async def chat_stream(
    messages: list[dict],
    *,
    temperature: float = 0.3,
    max_tokens: int = 800,
    model: str | None = None,
):
    """流式返回文本增量；结束时记录用量。用 async for 消费。"""
    started = time.perf_counter()
    usage = None
    try:
        stream = await get_client().chat.completions.create(
            model=model or MODEL_CHAT,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
            stream_options={"include_usage": True},
        )
        async for chunk in stream:
            if chunk.usage:
                usage = chunk.usage
            delta = chunk.choices[0].delta.content if chunk.choices else None
            if delta:
                yield delta
    except Exception as e:
        raise LLMUnavailable(f"{type(e).__name__}: {e}") from e
    finally:
        latency_ms = int((time.perf_counter() - started) * 1000)
        await record_usage(usage, estimate_cost(usage), latency_ms)

