"""Datasets and evaluation runs.

relevant_documents are DOCUMENT IDS (legacy stored names and matched by substring; that is gone).
relevant_chunks are optional; a question that has them is scored at chunk level."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.knowledge import KnowledgeBaseOut
from app.schemas.rag import RagConfig

MAX_QUESTIONS = 200
MAX_LABELS_PER_QUESTION = 50


class ChunkLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    chunk_index: int = Field(ge=0)
    text_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")  # filled in by the server when absent


class QuestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = Field(default=None, min_length=1, max_length=64)
    question: str = Field(min_length=1, max_length=2000)
    expected_answer: str = Field(default="", max_length=4000)
    relevant_documents: list[uuid.UUID] = Field(default=[], max_length=MAX_LABELS_PER_QUESTION)
    relevant_chunks: list[ChunkLabel] = Field(default=[], max_length=MAX_LABELS_PER_QUESTION)


class DatasetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=400)
    questions: list[QuestionIn] = Field(default=[], max_length=MAX_QUESTIONS)


class DatasetPatch(BaseModel):
    """Only these three fields can change (legacy accepted any patch)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=400)
    questions: list[QuestionIn] | None = Field(default=None, max_length=MAX_QUESTIONS)


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    name: str
    description: str
    questions: list[dict[str, Any]]
    created_date: datetime
    updated_date: datetime


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=140)
    config: RagConfig | None = None
    llm_eval: bool = False


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    dataset_id: uuid.UUID
    knowledge_base_id: uuid.UUID | None
    name: str | None
    config: dict[str, Any]
    metrics: dict[str, Any]
    per_question: list[dict[str, Any]]
    llm_eval: bool | None
    llm_score: Decimal | None
    status: str
    total_ms: int | None
    chunk_source: str | None
    chunk_count: int | None
    created_date: datetime


class DatasetDetail(BaseModel):
    dataset: DatasetOut
    runs: list[RunOut]
    kb: KnowledgeBaseOut | None
