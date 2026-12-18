"""BM25 (k1 1.5, b 0.75) exactly as legacy `bm25Scores`. Pure: corpus statistics are passed in, there is
no database access. This is real BM25 over the legacy tokenizer (stemmed, stopwords removed)."""

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

BM25_K1 = 1.5
BM25_B = 0.75


@dataclass(frozen=True)
class CorpusStats:
    total: int  # number of chunks in the pool
    avgdl: float  # mean token count per chunk
    df: Mapping[str, int]  # number of chunks containing each token


def build_corpus_stats(doc_tokens: Sequence[Sequence[str]]) -> CorpusStats:
    """Legacy buildBm25 statistics from already-tokenized chunks."""
    df: Counter[str] = Counter()
    total_length = 0
    for tokens in doc_tokens:
        total_length += len(tokens)
        df.update(set(tokens))
    return CorpusStats(total=len(doc_tokens), avgdl=total_length / max(1, len(doc_tokens)), df=dict(df))


def bm25_raw_score(
    query_tokens: Sequence[str],
    doc_tokens: Sequence[str],
    stats: CorpusStats,
    k1: float = BM25_K1,
    b: float = BM25_B,
) -> float:
    """Raw (un-normalised) BM25 sum for one chunk. Repeated query tokens count repeatedly, as in legacy."""
    return bm25_score_from_counts(query_tokens, Counter(doc_tokens), len(doc_tokens), stats, k1, b)


def term_stats(doc_tokens: Sequence[str]) -> tuple[dict[str, int], int]:
    """What ingestion stores per chunk: term -> count and the token total (the BM25 document length)."""
    return dict(Counter(doc_tokens)), len(doc_tokens)


def bm25_score_from_counts(
    query_tokens: Sequence[str],
    counts: Mapping[str, int],
    dl: int,
    stats: CorpusStats,
    k1: float = BM25_K1,
    b: float = BM25_B,
) -> float:
    """Same arithmetic, in the same order, as bm25_raw_score, from stored term counts instead of tokens."""
    score = 0.0
    for token in query_tokens:
        tf = counts.get(token)
        if not tf:
            continue
        df = stats.df.get(token, 0)
        idf = math.log(1 + (stats.total - df + 0.5) / (df + 0.5))
        denom = tf + k1 * (1 - b + (b * dl) / (stats.avgdl or 1))
        score += idf * ((tf * (k1 + 1)) / (denom or 1))
    return score
