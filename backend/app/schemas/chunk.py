import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.knowledge import (
    CHUNK_OVERLAP_MAX,
    CHUNK_OVERLAP_MIN,
    CHUNK_SIZE_MAX,
    CHUNK_SIZE_MIN,
    ChunkingStrategy,
    check_overlap,
)


class ChunkOut(BaseModel):
    """No embedding vector is returned here."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    knowledge_base_id: uuid.UUID
    document_id: uuid.UUID
    document_name: str
    text: str
    page: int | None
    section: str | None
    chunk_index: int
    char_count: int | None
    token_count: int | None
    chunking_strategy: str | None
    embedding_model: str | None


class ChunkPage(BaseModel):
    items: list[ChunkOut]
    total: int
    limit: int
    offset: int


class ChunkPreviewRequest(BaseModel):
    """Any field left out falls back to the knowledge base's setting."""

    model_config = ConfigDict(extra="forbid")

    chunking_strategy: ChunkingStrategy | None = None
    chunk_size: int | None = Field(default=None, ge=CHUNK_SIZE_MIN, le=CHUNK_SIZE_MAX)
    chunk_overlap: int | None = Field(default=None, ge=CHUNK_OVERLAP_MIN, le=CHUNK_OVERLAP_MAX)

    @model_validator(mode="after")
    def _overlap(self):
        if self.chunk_size is not None and self.chunk_overlap is not None:
            check_overlap(self.chunk_size, self.chunk_overlap)
        return self


class PreviewChunk(BaseModel):
    text: str
    page: int
    section: str
    chunk_index: int
    char_count: int
    token_count: int


class ChunkPreview(BaseModel):
    """Nothing here is saved. token_count is an estimate (words x 1.3), not a tokenizer count."""

    chunking_strategy: str
    chunk_size: int
    chunk_overlap: int
    chunks: list[PreviewChunk]
    total_before_cap: int
    dropped_by_cap: int
    stats: dict[str, int]
    warning: str = ""
