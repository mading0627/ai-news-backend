from typing import Literal, Optional

from pydantic import BaseModel, Field


class SummaryRequest(BaseModel):
    newsId: Optional[int] = Field(None, description="数据库里的新闻 ID，传了就不用再传 content")
    title: Optional[str] = Field(None, description="标题，可选，帮助模型抓住主题")
    content: Optional[str] = Field(None, description="正文；不传 newsId 时必填")
    forceRefresh: bool = Field(False, description="true 时跳过缓存重新生成")


class QARequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    topK: int = Field(4, ge=1, le=10)
    categoryId: Optional[int] = None
    domain: Literal["auto", "news", "docs"] = Field(
        "news", description="知识域：news=只查新闻（默认） / docs=只查制度文档 / auto=两者混合"
    )


class TicketRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000, description="用户工单原文")
    orderId: Optional[str] = None


class TicketDecision(BaseModel):
    threadId: str
    decision: str = Field("approve", description="approve 通过 / revise 退回重写 / reject 驳回转人工")
    feedback: str = Field("", description="退回时的修改意见")
    editedReply: Optional[str] = None
