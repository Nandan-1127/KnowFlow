"""Pipeline Studio experiments. Request: 2 to 4 variants, each a RagConfig plus optional chunking.

A variant that leaves `embedding_model` or the chunking fields out uses the knowledge base's own values (it does NOT
fall back to the RagConfig default, which would silently build a variant). Other RagConfig fields keep their defaults.
Studio runs ONE retrieval per variant: rerank_top_k, max_retries and query_transform are stored but not used."""

import uuid
from datetime import datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.knowledge import (
    CHUNK_OVERLAP_MAX,
    CHUNK_OVERLAP_MIN,
    CHUNK_SIZE_MAX,
    CHUNK_SIZE_MIN,
    KnowledgeBaseOut,
    check_overlap,
)
from app.schemas.rag import RagConfig

MIN_VARIANTS, MAX_VARIANTS = 2, 4


class VariantIn(RagConfig):
    chunking_strategy: Literal["fixed", "recursive", "structure"] | None = None
    chunk_size: int | None = Field(default=None, ge=CHUNK_SIZE_MIN, le=CHUNK_SIZE_MAX)
    chunk_overlap: int | None = Field(default=None, ge=CHUNK_OVERLAP_MIN, le=CHUNK_OVERLAP_MAX)

    @model_validator(mode="after")
    def _overlap(self) -> Self:
        if self.chunk_size is not None and self.chunk_overlap is not None:
            check_overlap(self.chunk_size, self.chunk_overlap)
        return self


class ExperimentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    workspace_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    name: str | None = Field(default=None, min_length=1, max_length=140)
    query: str = Field(min_length=3, max_length=600)
    variants: list[VariantIn] = Field(min_length=MIN_VARIANTS, max_length=MAX_VARIANTS)


class ExperimentOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    name: str | None
    query: str
    status: Literal["preparing", "completed", "failed"]  # derived from the variants, not stored
    configs: list[dict[str, Any]]
    results: list[dict[str, Any]]
    best_variant: str | None
    total_ms: int | None
    notes: str | None
    trace_id: uuid.UUID | None  # the studio trace; None while preparing
    created_date: datetime


class ExperimentDetail(BaseModel):
    experiment: ExperimentOut
    kb: KnowledgeBaseOut | None
