"""工单处理 Agent：分类 → 检索 → 起草 → 人工确认(interrupt) → 定稿。

LangGraph v1 的 interrupt/Command 让“暂停等人工”变成图里的一个节点，
状态由 checkpointer 保存在 thread 上，进程重启也能接着走（换成 SqliteSaver）。
"""

import json
import re
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from ai import llm, rag

CLASSIFY_SYSTEM = """你是客服工单分类器。只输出 JSON，不要解释：
{"category": "退款|报销|账号|功能故障|咨询|其他", "priority": "P0|P1|P2|P3", "reason": "一句话原因"}
分级规则：P0 支付失败/资金异常/大面积不可用；P1 核心功能不可用；P2 一般异常；P3 咨询建议。"""

DRAFT_SYSTEM = """你是客服。依据【知识库资料】写一条回复草稿：
1. 只使用资料里的信息，资料没有就写“需要人工进一步核实”；
2. 语气礼貌、结论先行，100 字以内；
3. 引用资料时用 [n] 标注。"""


class TicketState(TypedDict, total=False):
    ticket: str
    category: str
    priority: str
    reason: str
    retrieved: list[dict]
    draft: str
    feedback: str
    attempts: int
    final: str
    status: str


async def classify(state: TicketState) -> dict:
    try:
        result = await llm.chat(
            [
                {"role": "system", "content": CLASSIFY_SYSTEM},
                {"role": "user", "content": state["ticket"]},
            ],
            temperature=0,
            max_tokens=120,
        )
        raw = re.sub(r"^```(json)?|```$", "", result["text"].strip(), flags=re.M).strip()
        data = json.loads(raw)
        return {
            "category": data.get("category", "其他"),
            "priority": data.get("priority", "P3"),
            "reason": data.get("reason", ""),
        }
    except Exception as e:  # 分类失败不应阻断工单
        return {"category": "其他", "priority": "P3", "reason": f"分类降级: {e}"}


async def retrieve(state: TicketState) -> dict:
    return {"retrieved": rag.search(state["ticket"], top_k=3)}


def _draft_prompt(state: TicketState) -> str:
    hits = state.get("retrieved") or []
    if not hits:
        return "【知识库资料】无\n【工单】" + state["ticket"]
    blocks = [f"[{i + 1}] {h['title']}\n{h['text']}" for i, h in enumerate(hits)]
    return "【知识库资料】\n" + "\n\n".join(blocks) + "\n\n【工单】" + state["ticket"]


async def draft(state: TicketState) -> dict:
    messages = [
        {"role": "system", "content": DRAFT_SYSTEM},
        {"role": "user", "content": _draft_prompt(state)},
    ]
    if state.get("feedback"):
        messages.append(
            {"role": "user", "content": f"上一版草稿被退回，修改意见：{state['feedback']}"}
        )
    try:
        result = await llm.chat(messages, temperature=0.3, max_tokens=500)
        text = result["text"].strip()
    except llm.LLMUnavailable:
        text = "模型不可用，已转人工处理。[系统降级]"
    return {"draft": text, "attempts": (state.get("attempts") or 0) + 1}


async def review(state: TicketState) -> dict:
    """在这里暂停，把草稿交给人工；resume 时把 decision 带回来。"""
    payload = {
        "draft": state.get("draft", ""),
        "category": state.get("category"),
        "priority": state.get("priority"),
        "citations": [
            {"title": h["title"], "score": h["score"]} for h in (state.get("retrieved") or [])
        ],
    }
    decision = interrupt(payload)
    if isinstance(decision, dict):
        return {
            "feedback": decision.get("feedback", ""),
            "status": decision.get("decision", "approve"),
        }
    return {"status": str(decision)}


def route_after_review(state: TicketState) -> str:
    status = state.get("status", "approve")
    if status == "approve":
        return "finalize"
    if status in ("revise", "edit"):
        return "draft"
    return "drop"


async def finalize(state: TicketState) -> dict:
    return {"final": state.get("draft", ""), "status": "approved"}


async def drop(state: TicketState) -> dict:
    return {"final": "", "status": "rejected"}


def _build_graph():
    builder = StateGraph(TicketState)
    builder.add_node("classify", classify)
    builder.add_node("retrieve", retrieve)
    builder.add_node("draft", draft)
    builder.add_node("review", review)
    builder.add_node("finalize", finalize)
    builder.add_node("drop", drop)

    builder.add_edge(START, "classify")
    builder.add_edge("classify", "retrieve")
    builder.add_edge("retrieve", "draft")
    builder.add_edge("draft", "review")
    builder.add_conditional_edges(
        "review", route_after_review, {"finalize": "finalize", "draft": "draft", "drop": "drop"}
    )
    builder.add_edge("finalize", END)
    builder.add_edge("drop", END)
    return builder.compile(checkpointer=InMemorySaver())


graph = _build_graph()


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


async def start(ticket: str, thread_id: str) -> dict:
    state = await graph.ainvoke({"ticket": ticket, "attempts": 0}, _config(thread_id))
    pending = state.get("__interrupt__")
    return {
        "threadId": thread_id,
        "status": "pending_review" if pending else state.get("status", "done"),
        "category": state.get("category"),
        "priority": state.get("priority"),
        "reason": state.get("reason"),
        "draft": state.get("draft"),
        "attempts": state.get("attempts"),
        "citations": [
            {"title": h["title"], "score": h["score"]} for h in (state.get("retrieved") or [])
        ],
    }


async def decide(thread_id: str, decision: str, feedback: str = "") -> dict:
    state = await graph.ainvoke(
        Command(resume={"decision": decision, "feedback": feedback}), _config(thread_id)
    )
    pending = state.get("__interrupt__")
    return {
        "threadId": thread_id,
        "status": "pending_review" if pending else state.get("status", "done"),
        "draft": state.get("draft"),
        "final": state.get("final"),
        "attempts": state.get("attempts"),
    }
