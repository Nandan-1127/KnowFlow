import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.schemas.knowledge import KnowledgeBaseOut


class TraceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    kind: str
    status: str
    query: str | None
    knowledge_base_id: uuid.UUID | None
    conversation_id: uuid.UUID | None
    total_ms: int | None
    retrieval_ms: int | None
    rerank_ms: int | None
    generation_ms: int | None
    candidate_count: int | None
    evidence_count: int | None
    retries: int | None
    nodes: list[dict[str, Any]] | None
    config: dict[str, Any] | None
    models: dict[str, Any] | None
    classification: dict[str, Any] | None
    subqueries: list[str] | None
    outcome: str | None
    error: str | None
    created_date: datetime


class TraceDetail(BaseModel):
    trace: TraceOut
    kb: KnowledgeBaseOut | None


class TraceStats(BaseModel):
    total: int
    errors: int
    warnings: int
    avg_total_ms: int
    avg_retrieval_ms: int
    retries: int
