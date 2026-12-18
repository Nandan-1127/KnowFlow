"""RagConfig. Legacy did not validate it; unknown keys are rejected here.

No chunking_strategy/chunk_size/chunk_overlap yet: chat searches the KB's indexed chunks only."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RagFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_ids: list[uuid.UUID] = []
    section: str = Field(default="", max_length=200)
    page_min: int | None = Field(default=None, ge=0)
    page_max: int | None = Field(default=None, ge=0)


Reranker = Literal["none", "heuristic-rerank", "cross-encoder"]
RERANKER_VALUES: tuple[str, ...] = ("none", "heuristic-rerank", "cross-encoder")


def normalise_rerank(value: Any) -> Any:
    """Old stored configs used a boolean: true -> heuristic-rerank, false -> none. Anything else passes through unchanged."""
    if value is True:
        return "heuristic-rerank"
    if value is False:
        return "none"
    return value


def rerank_mode(config: dict[str, Any]) -> str:
    """The reranker of a config dict (stored or merged) as one of RERANKER_VALUES; a missing key means the default."""
    value = normalise_rerank(config.get("rerank", "heuristic-rerank"))
    if value not in RERANKER_VALUES:
        raise ValueError(f"Unknown reranker '{value}'. Use one of: {', '.join(RERANKER_VALUES)}.")
    return value


class RagConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    embedding_model: Literal["semantic-bge", "semantic-minilm", "hashed-128"] = "semantic-minilm"
    retrieval_method: Literal["dense", "bm25", "hybrid", "rrf"] = "hybrid"
    top_k: int = Field(default=6, ge=1, le=50)
    # none | heuristic-rerank (lexical heuristic, NOT neural) | cross-encoder (real model, needs the `ml` extra).
    # true/false from older clients and stored rows are accepted: true = heuristic-rerank, false = none.
    rerank: Reranker = "heuristic-rerank"
    rerank_top_k: int = Field(default=5, ge=1, le=30)
    max_retries: int = Field(default=2, ge=0, le=4)
    query_transform: bool = True
    filters: RagFilters = RagFilters()

    @field_validator("rerank", mode="before")
    @classmethod
    def _legacy_bool(cls, value: Any) -> Any:
        return normalise_rerank(value)


def merge_config(stored: dict[str, Any] | None, patch: RagConfig | None = None) -> dict[str, Any]:
    """defaults < stored < request; only `filters` is deep-merged (legacy mergeConfig)."""
    base = RagConfig().model_dump(mode="json")
    for layer in (stored or {}, patch.model_dump(mode="json", exclude_unset=True) if patch else {}):
        if "rerank" in layer:
            layer = {**layer, "rerank": normalise_rerank(layer["rerank"])}
        filters = {**base["filters"], **(layer.get("filters") or {})}
        base = {**base, **layer, "filters": filters}
    return base
