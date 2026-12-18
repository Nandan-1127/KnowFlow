"""'heuristic-rerank': 1:1 port of legacy `crossEncoderScore` + `rerankCandidates`
(retrieval.server.js).

HONEST LABEL: the legacy function was NAMED "cross encoder" but it is a lexical heuristic (query-term overlap,
character trigrams, term proximity, best-sentence locality, length fit). It is not a neural model and is labelled
exactly "heuristic-rerank" everywhere. The real model lives in rerank_cross.py.
"""

import time
from collections.abc import Sequence

from app.services.ingestion.chunking import split_sentences
from app.services.rag.embeddings_hashed import char_trigrams, tokenize
from app.services.rag.rerank_types import HEURISTIC_LABEL, RerankCandidate, RerankHit, RerankResult
from app.services.rag.text import js_round

LABEL = HEURISTIC_LABEL
LEGACY_DEFAULT_TOP_K = 5


def heuristic_score(query: str, text: str) -> float:
    """Legacy crossEncoderScore. 0..1, rounded to 4 dp like JS Math.round(x * 10000) / 10000."""
    query_tokens = tokenize(query)
    if not query_tokens:
        return 0.0
    chunk_tokens = tokenize(text)
    chunk_set = set(chunk_tokens)
    if not chunk_set:
        return 0.0

    unique = list(dict.fromkeys(query_tokens))
    matched = [t for t in unique if t in chunk_set]
    overlap = len(matched) / len(unique)

    trigram_hits = 0
    trigram_total = 0
    for token in unique:
        for gram in char_trigrams(token):
            trigram_total += 1
            if any(gram in candidate for candidate in chunk_tokens):
                trigram_hits += 1
    fuzzy = trigram_hits / trigram_total if trigram_total else 0.0

    positions = sorted(chunk_tokens.index(t) for t in matched if t in chunk_set)
    proximity = 0.0
    if len(positions) > 1:
        span = positions[-1] - positions[0] + 1
        proximity = min(1.0, len(positions) / max(1.0, span / 8))
    elif len(positions) == 1:
        proximity = 0.35

    best_sentence = 0
    for sentence in split_sentences(text):
        sentence_tokens = set(tokenize(sentence))
        best_sentence = max(best_sentence, sum(1 for t in unique if t in sentence_tokens))
    locality = min(1.0, best_sentence / len(unique)) if unique else 0.0

    length_fit = 1 - min(1.0, abs(len(chunk_tokens) - 120) / 320)

    raw = 0.42 * overlap + 0.16 * fuzzy + 0.18 * proximity + 0.16 * locality + 0.08 * length_fit
    return js_round(max(0.0, min(1.0, raw)) * 10000) / 10000


def rerank_heuristic(
    query: str, candidates: Sequence[RerankCandidate], top_k: int | None = LEGACY_DEFAULT_TOP_K
) -> RerankResult:
    """Legacy rerankCandidates: score every candidate, stable sort by score (ties keep input order), keep top_k
    (legacy default 5; None keeps all)."""
    started = time.perf_counter()
    scored = [(i + 1, c.chunk_id, heuristic_score(query, c.text)) for i, c in enumerate(candidates)]
    scored.sort(key=lambda item: -item[2])  # Python's sort is stable, like JS's
    if top_k is not None:
        scored = scored[:top_k]
    hits = [RerankHit(chunk_id, original, new, score) for new, (original, chunk_id, score) in enumerate(scored, 1)]
    return RerankResult(LABEL, hits, (time.perf_counter() - started) * 1000)
