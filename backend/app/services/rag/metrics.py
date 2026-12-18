"""Retrieval metrics: a 1:1 port of the original JavaScript metrics module. Pure functions.

`relevance` is a ranked list of truthy/falsy flags (JS truthiness: 0, "", None, False, NaN are false);
`total_relevant` is the number of labelled relevant items (document-level labels in the legacy app).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

KEYS = ("precision_at_k", "recall_at_k", "map", "mrr", "ndcg_at_k")


def _truthy(v: Any) -> bool:
    if isinstance(v, float) and math.isnan(v):
        return False
    return bool(v)


def _hits(flags: Sequence[Any]) -> int:
    return sum(1 for v in flags if _truthy(v))


def _window(relevance: Sequence[Any], k: int) -> Sequence[Any]:
    # JS slice(0, k): k > len -> everything; k < 0 counts from the end; k == 0 -> nothing
    return relevance[:k]


def _safe_div(a: float, b: float) -> float:
    return a / b if b else 0.0


def precision_at_k(relevance: Sequence[Any], k: int) -> float:
    window = _window(relevance, k)
    if not window:
        return 0.0
    return _safe_div(_hits(window), len(window))  # divides by the window actually returned, not by k


def recall_at_k(relevance: Sequence[Any], total_relevant: int, k: int) -> float:
    if not total_relevant:
        return 0.0
    return min(1.0, _safe_div(_hits(_window(relevance, k)), total_relevant))


def average_precision(relevance: Sequence[Any], total_relevant: int) -> float:
    if not total_relevant:
        return 0.0
    hits = 0
    total = 0.0
    for index, v in enumerate(relevance):  # the whole list, not cut at k (as in JS)
        if not _truthy(v):
            continue
        hits += 1
        total += hits / (index + 1)
    return min(1.0, _safe_div(total, total_relevant))


def reciprocal_rank(relevance: Sequence[Any]) -> float:
    for index, v in enumerate(relevance):
        if _truthy(v):
            return 1 / (index + 1)
    return 0.0


def ndcg_at_k(relevance: Sequence[Any], total_relevant: int, k: int) -> float:
    dcg = 0.0
    for index, v in enumerate(_window(relevance, k)):
        if _truthy(v):
            dcg += 1 / math.log2(index + 2)
    idcg = 0.0
    for i in range(max(0, min(total_relevant, k))):
        idcg += 1 / math.log2(i + 2)
    return _safe_div(dcg, idcg)


def round4(value: Any, digits: int = 4) -> float:
    """JS round(): Math.round(Number(value) * 10**digits) / 10**digits, NaN/None -> 0."""
    try:
        n = float(value)
    except (TypeError, ValueError):
        n = 0.0
    if math.isnan(n):
        n = 0.0
    factor = 10**digits
    return math.floor(n * factor + 0.5) / factor


def compute_metrics(relevance: Sequence[Any], total_relevant: int, k: int) -> dict[str, float]:
    return {
        "precision_at_k": round4(precision_at_k(relevance, k)),
        "recall_at_k": round4(recall_at_k(relevance, total_relevant, k)),
        "map": round4(average_precision(relevance, total_relevant)),
        "mrr": round4(reciprocal_rank(relevance)),
        "ndcg_at_k": round4(ndcg_at_k(relevance, total_relevant, k)),
    }


def aggregate_metrics(per_question: Sequence[dict]) -> dict[str, float]:
    if not per_question:
        return {**{key: 0 for key in KEYS}, "questions": 0}
    out: dict[str, float] = {"questions": len(per_question)}
    for key in KEYS:
        out[key] = round4(sum((row.get(key) or 0) for row in per_question) / len(per_question))
    return out
