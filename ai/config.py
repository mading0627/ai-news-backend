"""AI 层的配置。所有可调参数都走环境变量，代码里不写死密钥。"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# 模型接入（DeepSeek 走 OpenAI 兼容协议，换供应商只改这两个变量）
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
MODEL_CHAT = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

# 单价：元 / 百万 token。默认值只是占位，请按官网价目表在 .env 覆盖
PRICE_INPUT_PER_M = float(os.getenv("PRICE_INPUT_PER_M", "0.5"))
PRICE_INPUT_CACHED_PER_M = float(os.getenv("PRICE_INPUT_CACHED_PER_M", "0.1"))
PRICE_OUTPUT_PER_M = float(os.getenv("PRICE_OUTPUT_PER_M", "2.0"))

# 存储
CHROMA_DIR = os.getenv("CHROMA_DIR", str(BASE_DIR / ".data" / "chroma"))
CHROMA_COLLECTION = os.getenv("CHROMA_COLLECTION", "news_docs")
SUMMARY_TTL = int(os.getenv("AI_SUMMARY_TTL", "86400"))

# 向量模型：local = Chroma 自带 MiniLM（384 维，零依赖）；dashscope = 千问 text-embedding-v3（1024 维）
EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "auto")
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")
DASHSCOPE_BASE_URL = os.getenv(
    "DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"
)
DASHSCOPE_EMBED_MODEL = os.getenv("DASHSCOPE_EMBED_MODEL", "text-embedding-v3")

# 超时与降级
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "30"))
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "2"))
FALLBACK_SUMMARY = "模型服务暂时不可用，已返回原文段落，请稍后重试。"
FALLBACK_ANSWER = "抱歉，我暂时无法基于现有资料回答这个问题，请换个问法或稍后再试。"


def estimate_cost(usage) -> float:
    """按 token 用量估算成本（元）。usage 缺字段时按 0 计。"""
    if usage is None:
        return 0.0
    cached = getattr(usage, "prompt_cache_hit_tokens", 0) or 0
    prompt = getattr(usage, "prompt_tokens", 0) or 0
    completion = getattr(usage, "completion_tokens", 0) or 0
    miss = max(prompt - cached, 0)
    return (
        miss * PRICE_INPUT_PER_M
        + cached * PRICE_INPUT_CACHED_PER_M
        + completion * PRICE_OUTPUT_PER_M
    ) / 1_000_000
