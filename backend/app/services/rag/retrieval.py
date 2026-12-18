"""Retrieval service: one entry point over dense, BM25, hybrid and RRF, with an optional reranker.

Ported from legacy retrieval.server.js. The query is embedded with the KB's ACTIVE embedding model through the
registry. 'hashed-128' is a HEURISTIC (feature hashing); 'semantic-*' are real neural models. BM25 is real BM25
over the legacy tokenizer. A dense search only sees chunks that have vectors for the active model.

Hybrid and RRF fuse two candidate lists of up to CANDIDATE_DEPTH chunks each. Legacy fused the whole pool;
for a KB of at most CANDIDATE_DEPTH chunks the two are the same, for a larger one it is an approximation.

Reranking (7c): rerank = "none" | "cross-encoder" | "heuristic-rerank". The first RERANK_DEPTH (30) retrieved chunks
are reranked, then the best top_k are returned, so with a reranker at most 30 results come back. "cross-encoder" is a
real neural model (needs the `ml` extra; a missing package raises, there is no fallback). "heuristic-rerank" is the
legacy lexical heuristic, NOT a neural model. Reranked results keep `score` (the retrieval score) and add `reranker`,
`original_rank`, `new_rank`, `rerank_score` and `rerank_ms`; `rank` equals `new_rank`.
"""

import asyncio
import uuid
from typing import Literal, NamedTuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk
from app.repositories.chunks import ChunkRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.scope import WorkspaceScope
from app.services.rag.bm25_db import bm25_search
from app.services.rag.dense import dense_search
from app.services.rag.filters import ChunkFilters
from app.services.rag.fusion import Scored, merge_scores, normalise, reciprocal_rank_fusion
from app.services.rag.rerank_cross import MAX_CANDIDATES, get_cross_reranker
from app.services.rag.rerank_heuristic import rerank_heuristic
from app.services.rag.rerank_types import CROSS_LABEL, HEURISTIC_LABEL, RERANKERS, RerankCandidate, RerankResult

Mode = Literal["dense", "bm25", "hybrid", "rrf"]
MODES: tuple[str, ...] = ("dense", "bm25", "hybrid", "rrf")
CANDIDATE_DEPTH = 200
RERANK_DEPTH = MAX_CANDIDATES  # candidates handed to a reranker (the cross-encoder takes at most 30)
Rerank = Literal["none", "cross-encoder", "heuristic-rerank"]


class RetrievedChunk(NamedTuple):
    chunk_id: uuid.UUID
    rank: int  # 1-based
    score: float  # the final score of `mode`, as legacy returns it
    dense_score: float | None  # raw cosine; None when the chunk was not in the dense candidates
    bm25_score: float | None  # raw BM25 sum; None when the chunk had no query term
    document_id: uuid.UUID
    document_name: str
    page: int | None
    section: str | None
    chunk_index: int
    text: str
    # Reranker fields (7c). All None when rerank == "none".
    reranker: str | None = None  # exactly "cross-encoder" or "heuristic-rerank"
    original_rank: int | None = None  # 1-based rank before reranking
    new_rank: int | None = None  # 1-based rank after reranking (== rank)
    rerank_score: float | None = None  # the reranker's own score (different scale per reranker)
    rerank_ms: float | None = None  # total reranker time for the whole call, same on every row


async def _dense_list(session, scope, kb_id, model, query, depth, filters) -> list[Scored]:
    hits = await dense_search(session, scope, kb_id, model, query, depth, filters)
    raw = [Scored(id=str(h.chunk_id), dense_score=h.similarity) for h in hits]
    return normalise(raw, "dense_score", signed=True)


async def _bm25_list(session, scope, kb_id, query, depth, filters) -> list[Scored]:
    hits = await bm25_search(session, scope, kb_id, query, depth, filters)
    return [Scored(id=str(h.chunk_id), score=h.score, bm25_score=h.bm25_score) for h in hits]


async def retrieve(
    session: AsyncSession,
    scope: WorkspaceScope,
    knowledge_base_id: uuid.UUID,
    query: str,
    mode: Mode = "hybrid",
    top_k: int = 10,
    filters: ChunkFilters | None = None,
    rerank: Rerank = "none",
) -> list[RetrievedChunk]:
    if rerank not in RERANKERS:
        raise ValueError(f"Unknown reranker '{rerank}'. Use one of: {', '.join(RERANKERS)}.")
    if mode not in MODES:
        raise ValueError(f"Unknown retrieval mode '{mode}'. Use one of: {', '.join(MODES)}.")
    if top_k < 1:
        raise ValueError("top_k must be at least 1")
    kb = await KnowledgeBaseRepository(session, scope).require(knowledge_base_id)
    model = kb.embedding_model
    depth = max(CANDIDATE_DEPTH, top_k)
    dense = await _dense_list(session, scope, kb.id, model, query, depth, filters) if mode != "bm25" else []
    bm25 = await _bm25_list(session, scope, kb.id, query, depth, filters) if mode != "dense" else []
    if mode == "dense":
        ranked = dense
    elif mode == "bm25":
        ranked = bm25
    elif mode == "hybrid":
        ranked = merge_scores(dense, bm25)
    else:
        ranked = reciprocal_rank_fusion(dense, bm25)
    ranked = ranked[: top_k if rerank == "none" else max(top_k, RERANK_DEPTH)]
    if not ranked:
        return []
    rows = await ChunkRepository(session, scope).list(Chunk.id.in_([uuid.UUID(r.id) for r in ranked]))
    by_id = {str(c.id): c for c in rows}
    pairs = [(r, c) for r in ranked if (c := by_id.get(r.id)) is not None]
    if rerank == "none":
        return [
            RetrievedChunk(c.id, i + 1, r.score, r.dense_score, r.bm25_score, c.document_id, c.document_name, c.page,
                           c.section, c.chunk_index, c.text)
            for i, (r, c) in enumerate(pairs)
        ]
    result = await _rerank(rerank, query, [RerankCandidate(c.id, c.text) for _, c in pairs][:RERANK_DEPTH])
    by_chunk = {c.id: (r, c) for r, c in pairs}
    return [
        RetrievedChunk(c.id, h.new_rank, r.score, r.dense_score, r.bm25_score, c.document_id, c.document_name, c.page,
                       c.section, c.chunk_index, c.text, result.reranker, h.original_rank, h.new_rank, h.score,
                       result.latency_ms)
        for h in result.hits[:top_k]
        for r, c in [by_chunk[h.chunk_id]]
    ]


async def _rerank(rerank: str, query: str, candidates: list[RerankCandidate]) -> RerankResult:
    """Run the chosen reranker off the event loop (the cross-encoder is CPU-bound and blocking)."""
    if rerank == CROSS_LABEL:
        return await asyncio.to_thread(get_cross_reranker().rerank, query, candidates)
    assert rerank == HEURISTIC_LABEL
    return await asyncio.to_thread(rerank_heuristic, query, candidates, None)
