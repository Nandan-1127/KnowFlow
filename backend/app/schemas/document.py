import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

NAME_MAX = 200
PASTE_MAX_CHARS = 400_000  # same limit as the old ingestDocument validator
PASTE_DEFAULT_NAME = "Pasted notes"  # the old uploader's default title


class DocumentCreate(BaseModel):
    """Either `file_id` (from POST /uploads) or `file_type: "paste"` with `text`. Nothing else is accepted."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    file_id: uuid.UUID | None = None
    file_type: Literal["paste"] | None = None
    name: str | None = Field(default=None, min_length=1, max_length=NAME_MAX)
    text: str | None = Field(default=None, max_length=PASTE_MAX_CHARS)

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if self.file_id is not None:
            if self.file_type is not None or self.text is not None:
                raise ValueError("send either file_id, or file_type 'paste' with text, not both")
        elif self.file_type == "paste":
            if not self.text:
                raise ValueError("text is required when file_type is 'paste'")
        else:
            raise ValueError("send file_id, or file_type 'paste' with text")
        return self


class DocumentOut(BaseModel):
    """No `text` (can be large) and no storage key (internal)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    name: str
    file_type: str
    size_bytes: int | None
    page_count: int | None
    status: str
    chunk_count: int | None
    char_count: int | None
    sections: list[str] | None
    chunking_strategy: str | None
    embedding_model: str | None
    processing_ms: int | None
    error: str | None
    created_date: datetime
    updated_date: datetime
