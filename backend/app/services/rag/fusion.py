"""Score normalisation, hybrid blend (alpha 0.55) and Reciprocal Rank Fusion (k 60), ported from legacy
retrieval.server.js (normalise, mergeScores, reciprocalRankFusion, denseScores). Pure, no DB.
Ties keep input order (JS sort is stable; so is Python's)."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.services.rag.embeddings_hashed import cosine

HYBRID_ALPHA = 0.55
RRF_K = 60


@dataclass(frozen=True)
class Scored:
    id: str
    score: float = 0.0  # final score of the method that produced this list
    dense_score: float | None = None  # raw cosine
    bm25_score: float | None = None  # raw BM25 sum


def normalise(results: Sequence[Scored], key: str, signed: bool = False) -> list[Scored]:
    """Min-max (or, if signed, (x+1)/2 clamped at 0) over raw `key`, sorted by score descending."""
    if not results:
        return []
    values = [getattr(r, key) for r in results]
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1.0
    out = [
        replace(r, score=max(0.0, (getattr(r, key) + 1) / 2) if signed else (getattr(r, key) - lo) / span)
        for r in results
    ]
    return sorted(out, key=lambda r: r.score, reverse=True)


def bm25_rank(ids: Sequence[str], raw_scores: Sequence[float]) -> list[Scored]:
    return normalise([Scored(id=i, bm25_score=s) for i, s in zip(ids, raw_scores)], "bm25_score")


def dense_rank(query_vector: list[float], vectors: Sequence[tuple[str, list[float]]]) -> list[Scored]:
    return normalise([Scored(id=i, dense_score=cosine(query_vector, v)) for i, v in vectors], "dense_score", signed=True)


def merge_scores(dense: Sequence[Scored], bm25: Sequence[Scored], alpha: float = HYBRID_ALPHA) -> list[Scored]:
    """Hybrid: alpha*dense + (1-alpha)*bm25 on the normalised scores; a chunk missing from one list scores 0 there."""
    merged: dict[str, Scored] = {}
    for item in dense:
        merged[item.id] = Scored(id=item.id, score=alpha * item.score, dense_score=item.dense_score)
    for item in bm25:
        existing = merged.get(item.id)
        if existing:
            merged[item.id] = replace(existing, bm25_score=item.bm25_score, score=existing.score + (1 - alpha) * item.score)
        else:
            merged[item.id] = Scored(id=item.id, score=(1 - alpha) * item.score, bm25_score=item.bm25_score)
    return sorted(merged.values(), key=lambda r: r.score, reverse=True)


def reciprocal_rank_fusion(dense: Sequence[Scored], bm25: Sequence[Scored], k: int = RRF_K) -> list[Scored]:
    """RRF over the two ranked lists (rank is 0-based, as in legacy), scaled so the best result is 1."""
    merged: dict[str, Scored] = {}

    def touch(item: Scored, rank: int, which: str) -> None:
        existing = merged.get(item.id) or Scored(id=item.id)
        fields = {"score": existing.score + 1 / (k + rank + 1)}
        if which == "dense":
            fields["dense_score"] = item.dense_score
        else:
            fields["bm25_score"] = item.bm25_score
        merged[item.id] = replace(existing, **fields)

    for rank, item in enumerate(dense):
        touch(item, rank, "dense")
    for rank, item in enumerate(bm25):
        touch(item, rank, "bm25")
    out = sorted(merged.values(), key=lambda r: r.score, reverse=True)
    top = (out[0].score if out else 0) or 1
    return [replace(r, score=r.score / top) for r in out]
