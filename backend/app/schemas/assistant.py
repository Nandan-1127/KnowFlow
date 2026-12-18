import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.knowledge import KnowledgeBaseOut
from app.schemas.rag import RagConfig


class ConversationCreate(BaseModel):
    workspace_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    title: str | None = Field(default=None, max_length=120)
    config: RagConfig | None = None


class MessageCreate(BaseModel):
    question: str = Field(max_length=2000)
    config: RagConfig | None = None

    @field_validator("question")
    @classmethod
    def long_enough(cls, value: str) -> str:
        if len(value.strip()) < 2:
            raise ValueError("question must be at least 2 characters")
        return value


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    title: str | None
    message_count: int | None
    last_message_at: datetime | None
    config: dict[str, Any]
    created_date: datetime
    updated_date: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    citations: list[int] | None
    evidence: list[dict[str, Any]] | None
    analysis: dict[str, Any] | None
    trace_id: uuid.UUID | None
    latency_ms: int | None
    created_date: datetime


class ConversationDetail(BaseModel):
    conversation: ConversationOut
    messages: list[MessageOut]
    kb: KnowledgeBaseOut | None


class MessageExchange(BaseModel):
    user_message: MessageOut
    assistant_message: MessageOut
    trace_id: uuid.UUID
