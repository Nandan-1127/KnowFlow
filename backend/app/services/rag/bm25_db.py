"""BM25 over the chunks table, without loading the knowledge base into memory.

Same numbers as the legacy `bm25Scores` (and as `bm25.py`), from statistics kept in the database:
- pool statistics (N, total length, document frequency of the QUERY terms only) come from one SQL aggregate;
- only chunks that contain at least one query term are fetched, and only (id, length, counts of those terms),
  never the chunk text. Cost grows with the number of matching chunks, not with the size of the KB.
- the legacy pool is the FILTERED set of chunks, so N, avgdl and df are computed over the filtered pool too.
Real BM25 (k1 1.5, b 0.75) over the heuristic legacy tokenizer (stemmed, stopwords removed).
"""

import uuid
from typing import NamedTuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.chunks import ChunkRepository
from app.repositories.scope import WorkspaceScope
from app.services.rag.bm25 import CorpusStats, bm25_score_from_counts
from app.services.rag.filters import ChunkFilters, filter_clauses
from app.services.rag.text import tokenize


class Bm25Hit(NamedTuple):
    chunk_id: uuid.UUID
    score: float  # legacy final BM25 score: raw min-max normalised over the whole pool, in [0, 1]
    bm25_score: float  # raw BM25 sum


class Bm25NotReady(RuntimeError):
    """Some chunks in the pool have no term statistics yet (created before migration 0004)."""


def normalise_sparse(raw: list[float], pool_size: int) -> list[float]:
    """Legacy min-max over the WHOLE pool when only the matching chunks are known: the other chunks score 0.
    Raw scores of matching chunks are > 0 (idf > 0), so the pool minimum is 0 unless every chunk matched."""
    if not raw:
        return []
    low = 0.0 if pool_size > len(raw) else min(raw)
    span = (max(raw) - low) or 1.0
    return [(r - low) / span for r in raw]


async def bm25_search(
    session: AsyncSession,
    scope: WorkspaceScope,
    kb_id: uuid.UUID,
    query: str,
    top_k: int,
    filters: ChunkFilters | None = None,
) -> list[Bm25Hit]:
    """Best `top_k` chunks by BM25, only those containing a query term (chunks scoring 0 are not returned; legacy
    would pad with them). Exact ties keep (document id, chunk index) order, which can differ from legacy load order."""
    if top_k < 1:
        raise ValueError("top_k must be at least 1")
    query_tokens = tokenize(query)
    terms = list(dict.fromkeys(query_tokens))  # unique, in query order; repeats still count in the score, as in legacy
    if not terms:
        return []
    repo = ChunkRepository(session, scope)
    clauses = filter_clauses(filters)
    pool = await repo.bm25_stats(kb_id, terms, *clauses)
    if pool.missing:
        raise Bm25NotReady(
            f"{pool.missing} chunk(s) have no term statistics yet. Run: python -m app.scripts.backfill_term_stats"
        )
    if pool.total == 0:
        return []
    stats = CorpusStats(total=pool.total, avgdl=pool.total_length / max(1, pool.total), df=pool.df)
    found = await repo.bm25_candidates(kb_id, terms, *clauses)
    raw = [bm25_score_from_counts(query_tokens, c.tf, c.term_count, stats) for c in found]
    final = normalise_sparse(raw, pool.total)
    hits = sorted((Bm25Hit(c.chunk_id, n, r) for c, n, r in zip(found, final, raw)), key=lambda h: h.score, reverse=True)
    return hits[:top_k]
