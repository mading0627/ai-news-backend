"""AI 接口：摘要（带缓存与成本统计）、文档问答、工单 Agent。"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

import json
import uuid

from ai import cache, llm, rag, ticket_agent
from ai.config import FALLBACK_ANSWER, FALLBACK_SUMMARY
from config.db_conf import get_database
from crud import news as news_crud
from schemas.ai import QARequest, SummaryRequest, TicketDecision, TicketRequest

router = APIRouter(prefix="/api/ai", tags=["ai"])

SUMMARY_SYSTEM = """你是新闻编辑，把文章压缩成给 App 用户看的速读卡。
只输出 JSON，不要解释，格式：
{"summary": "一句话总结，40 字以内", "keyPoints": ["要点1", "要点2", "要点3"], "tags": ["标签1", "标签2"]}
keyPoints 必须来自原文，不得编造；原文没提到的信息不要补。"""


def _extract_json(text: str) -> dict | None:
    import json

    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None


@router.post("/summary")
async def summarize(req: SummaryRequest, db: AsyncSession = Depends(get_database)):
    title, content, news_id = req.title, req.content, req.newsId
    if news_id is not None:
        news = await news_crud.get_news_detail(db, news_id)
        if not news:
            raise HTTPException(status_code=404, detail="新闻不存在")
        title, content = news.title, news.content
    if not content:
        raise HTTPException(status_code=400, detail="newsId 和 content 至少传一个")

    key = cache.summary_key(content, news_id)
    if not req.forceRefresh:
        cached = await cache.get_summary(key)
        if cached:
            return {"code": 200, "message": "命中缓存", "data": {**cached, "cached": True}}

    prompt = f"标题：{title or '（无）'}\n\n正文：\n{content[:6000]}"
    try:
        result = await llm.chat(
            [
                {"role": "system", "content": SUMMARY_SYSTEM},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
            max_tokens=500,
        )
    except llm.LLMUnavailable as e:
        # 降级：返回原文摘要，前端仍可展示
        return {
            "code": 200,
            "message": f"模型不可用，已降级：{e}",
            "data": {
                "summary": FALLBACK_SUMMARY,
                "keyPoints": [content[:80]],
                "tags": [],
                "cached": False,
                "degraded": True,
            },
        }

    parsed = _extract_json(result["text"]) or {
        "summary": result["text"][:80],
        "keyPoints": [],
        "tags": [],
    }
    data = {
        "summary": parsed.get("summary", ""),
        "keyPoints": parsed.get("keyPoints", [])[:5],
        "tags": parsed.get("tags", [])[:5],
        "usage": result["usage"],
        "costYuan": result["cost"],
        "latencyMs": result["latencyMs"],
    }
    await cache.set_summary(key, data)
    return {"code": 200, "message": "生成成功", "data": {**data, "cached": False}}


@router.get("/stats")
async def stats(day: str | None = None):
    return {"code": 200, "message": "success", "data": await cache.get_usage(day)}


QA_SYSTEM = """你是企业知识库助手，只依据【资料】回答用户问题。
规则：
1. 每个结论后用 [编号] 标注依据，例如 [1][2]；
2. 资料没有提到的内容，直接回答“资料中未提及”，禁止编造；
3. 回答不超过 200 字，先给结论再给依据。
如果资料与问题无关，只回答一句：资料中未提及。"""


def _build_qa_prompt(question: str, hits: list[dict]) -> str:
    blocks = [
        f"[{i + 1}] 标题：{h['title']}\n{h['text']}" for i, h in enumerate(hits)
    ]
    return f"【资料】\n" + "\n\n".join(blocks) + f"\n\n【问题】{question}"


def _citations(hits: list[dict]) -> list[dict]:
    return [
        {
            "index": i + 1,
            "title": h["title"],
            "docId": h["docId"],
            "kind": h.get("kind", "docs"),
            "url": f"/api/news/detail?id={h['docId']}" if h.get("kind") == "news" else None,
            "score": h["score"],
            "snippet": h["text"][:120],
        }
        for i, h in enumerate(hits)
    ]


def _kinds(domain: str) -> tuple[str, ...]:
    """把接口参数映射成检索知识域，非法值按 auto 处理。"""
    return {"news": ("news",), "docs": ("docs",)}.get(domain, rag.KINDS)


@router.post("/qa")
async def qa(req: QARequest):
    hits = rag.search(req.question, req.topK, kinds=_kinds(req.domain))
    if not hits:
        return {
            "code": 200,
            "message": "无相关资料，已拒答",
            "data": {"answer": FALLBACK_ANSWER, "refused": True, "citations": []},
        }
    try:
        result = await llm.chat(
            [
                {"role": "system", "content": QA_SYSTEM},
                {"role": "user", "content": _build_qa_prompt(req.question, hits)},
            ],
            temperature=0.1,
            max_tokens=600,
        )
    except llm.LLMUnavailable as e:
        return {
            "code": 200,
            "message": f"模型不可用，已降级：{e}",
            "data": {"answer": FALLBACK_ANSWER, "refused": True, "citations": _citations(hits), "degraded": True},
        }

    answer = result["text"]
    refused = answer.startswith("资料中未提及") or "无法" in answer[:12]
    return {
        "code": 200,
        "message": "success",
        "data": {
            "answer": answer,
            "refused": refused,
            "citations": _citations(hits),
            "usage": result["usage"],
            "costYuan": result["cost"],
            "latencyMs": result["latencyMs"],
        },
    }


def _sse(event: str, payload) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.get("/qa/stream")
async def qa_stream(question: str, topK: int = 4, domain: str = "auto"):
    """SSE 流式回答：先推 citations，再逐个 token 推 delta，最后 done。"""

    async def gen():
        hits = rag.search(question, topK, kinds=_kinds(domain))
        if not hits:
            yield _sse("citations", [])
            yield _sse("delta", {"text": FALLBACK_ANSWER})
            yield _sse("done", {"refused": True})
            return
        yield _sse("citations", _citations(hits))
        try:
            async for piece in llm.chat_stream(
                [
                    {"role": "system", "content": QA_SYSTEM},
                    {"role": "user", "content": _build_qa_prompt(question, hits)},
                ],
                temperature=0.1,
                max_tokens=600,
            ):
                yield _sse("delta", {"text": piece})
            yield _sse("done", {"refused": False})
        except llm.LLMUnavailable as e:
            yield _sse("delta", {"text": FALLBACK_ANSWER})
            yield _sse("done", {"refused": True, "error": str(e)})

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.post("/index")
async def build_index(source: str = "docs"):
    """source=docs 读 docs/ 目录；source=db 读 MySQL 里的新闻。"""
    if source == "docs":
        count = rag.index_items(rag.load_docs_from_dir(), kind="docs")
        return {
            "code": 200,
            "message": "索引完成",
            "data": {"docs": len(rag.load_docs_from_dir()), "chunks": count, "kind": "docs"},
        }
    if source == "news":
        from config.db_conf import AsyncSessionLocal
        from models.news import News
        from sqlalchemy import select

        async with AsyncSessionLocal() as session:
            rows = (await session.execute(select(News).limit(500))).scalars().all()
        items = [{"id": n.id, "title": n.title, "content": n.content} for n in rows]
        count = rag.index_items(items, kind="news")
        return {
            "code": 200,
            "message": "索引完成",
            "data": {"docs": len(items), "chunks": count, "kind": "news"},
        }
    # source=all：两个知识域一起建
    docs_count = rag.index_items(rag.load_docs_from_dir(), kind="docs")
    return {
        "code": 200,
        "message": "索引完成",
        "data": {"docs": docs_count, "chunks": docs_count, "kind": "docs"},
    }


@router.post("/ticket")
async def create_ticket(req: TicketRequest):
    """发起工单处理：分类→检索→起草→停在人工确认。"""
    thread_id = uuid.uuid4().hex
    data = await ticket_agent.start(req.text, thread_id)
    if req.orderId:
        data["orderId"] = req.orderId
    return {"code": 200, "message": "待人工确认", "data": data}


@router.post("/ticket/decision")
async def ticket_decision(req: TicketDecision):
    """人工确认：approve 定稿 / revise 带意见重写 / reject 驳回转人工。"""
    if req.editedReply:
        ticket_agent.graph.update_state(
            ticket_agent._config(req.threadId), {"draft": req.editedReply}
        )
    data = await ticket_agent.decide(req.threadId, req.decision, req.feedback)
    return {"code": 200, "message": "已处理", "data": data}


@router.get("/ticket/{thread_id}")
async def ticket_state(thread_id: str):
    snapshot = await ticket_agent.graph.aget_state(ticket_agent._config(thread_id))
    values = snapshot.values or {}
    return {
        "code": 200,
        "message": "success",
        "data": {
            "threadId": thread_id,
            "status": values.get("status", "running"),
            "category": values.get("category"),
            "priority": values.get("priority"),
            "draft": values.get("draft"),
            "final": values.get("final"),
            "next": list(snapshot.next),
        },
    }
