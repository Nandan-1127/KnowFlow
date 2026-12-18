"""Shared types for the two rerankers. Pure, no DB, no ML packages."""

from typing import Any, NamedTuple

HEURISTIC_LABEL = "heuristic-rerank"  # lexical heuristic: NOT a neural model
CROSS_LABEL = "cross-encoder"  # real neural cross-encoder (cross-encoder/ms-marco-MiniLM-L-6-v2)
RERANKERS: tuple[str, ...] = ("none", CROSS_LABEL, HEURISTIC_LABEL)


class RerankCandidate(NamedTuple):
    chunk_id: Any
    text: str


class RerankHit(NamedTuple):
    chunk_id: Any
    original_rank: int  # 1-based position in the candidate list given to the reranker
    new_rank: int  # 1-based position after reranking
    score: float  # the reranker's own score (scale differs between the two rerankers)


class RerankResult(NamedTuple):
    reranker: str  # exactly HEURISTIC_LABEL or CROSS_LABEL
    hits: list[RerankHit]
    latency_ms: float  # total time spent scoring (model loading excluded)
