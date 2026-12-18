"""Evidence sufficiency check, ported from legacy graph.server.js `assessEvidence`.
HEURISTIC, not a model: it only counts how many query tokens appear (as substrings) in the top-3 chunk
texts and looks at the top score. Thresholds are the legacy ones (coverage >= 0.55, or score >= 0.3 with
coverage >= 0.25)."""

from collections.abc import Mapping, Sequence
from typing import Any

from app.services.rag.text import js_round, tokenize


def assess_evidence(evidence: Sequence[Mapping[str, Any]], query: str) -> dict[str, Any]:
    """`evidence` items: {"text": str, "score": float, optional "rerank_score": float}, best first."""
    terms = tokenize(query)
    first = evidence[0] if evidence else {}
    top = first.get("rerank_score")
    if top is None:
        top = first.get("score")
    if top is None:
        top = 0
    joined = " ".join(str(item.get("text") or "").lower() for item in evidence[:3])
    covered = sum(1 for term in terms if term in joined)
    coverage = covered / len(terms) if terms else 0
    sufficient = len(evidence) > 0 and (coverage >= 0.55 or (top >= 0.3 and coverage >= 0.25))
    return {
        "top_score": js_round(top * 1000) / 1000,
        "coverage": js_round(coverage * 1000) / 1000,
        "sufficient": sufficient,
        "evidence_count": len(evidence),
    }
