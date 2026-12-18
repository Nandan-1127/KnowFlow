import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Limits for chunk size and overlap.
CHUNK_SIZE_MIN, CHUNK_SIZE_MAX = 200, 4000
CHUNK_OVERLAP_MIN, CHUNK_OVERLAP_MAX = 0, 1000
ChunkingStrategy = Literal["fixed", "recursive", "structure"]
# Embedding model ids.
EmbeddingModel = Literal["semantic-bge", "semantic-minilm", "hashed-128"]


def check_overlap(size: int, overlap: int) -> None:
    if overlap >= size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")


class _Fields(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")  # counts and status are server-owned


class KnowledgeBaseCreate(_Fields):
    workspace_id: uuid.UUID
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=400)
    chunking_strategy: ChunkingStrategy = "recursive"
    chunk_size: int = Field(default=800, ge=CHUNK_SIZE_MIN, le=CHUNK_SIZE_MAX)
    chunk_overlap: int = Field(default=120, ge=CHUNK_OVERLAP_MIN, le=CHUNK_OVERLAP_MAX)
    embedding_model: EmbeddingModel = "hashed-128"

    @model_validator(mode="after")
    def _overlap_below_size(self) -> Self:
        check_overlap(self.chunk_size, self.chunk_overlap)
        return self


class KnowledgeBaseUpdate(_Fields):
    """Every field optional. The overlap/size rule is re-checked against the stored values in the route."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=400)
    chunking_strategy: ChunkingStrategy | None = None
    chunk_size: int | None = Field(default=None, ge=CHUNK_SIZE_MIN, le=CHUNK_SIZE_MAX)
    chunk_overlap: int | None = Field(default=None, ge=CHUNK_OVERLAP_MIN, le=CHUNK_OVERLAP_MAX)
    embedding_model: EmbeddingModel | None = None

    @model_validator(mode="after")
    def _no_explicit_nulls(self) -> Self:
        nulled = [n for n in self.model_fields_set if getattr(self, n) is None]
        if nulled:
            raise ValueError(f"these fields cannot be null: {sorted(nulled)}")
        return self


class KnowledgeBaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str | None
    chunking_strategy: str
    chunk_size: int
    chunk_overlap: int
    embedding_model: str
    status: str
    document_count: int
    chunk_count: int
    last_indexed_at: datetime | None
    embedding_target: str | None  # set while a re-embedding job runs
    embedding_error: str | None  # why the last re-embedding job failed
    is_shadow: bool  # a hidden variant copy
    parent_kb_id: uuid.UUID | None
    created_date: datetime
    updated_date: datetime


class EmbeddingJobCreate(_Fields):
    model: EmbeddingModel
