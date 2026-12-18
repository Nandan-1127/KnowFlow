"""1:1 port (default lead text = legacy; the answer service passes a reason-specific lead) of legacy extractiveAnswer(): no model, the answer is built only from the evidence (first two sentences
of the top three passages), with citations [1..n]. Used when the model is unavailable."""

from collections.abc import Mapping, Sequence
from typing import Any

from app.services.ingestion.chunking import split_sentences
from app.services.llm.prompts import EvidenceItem, as_evidence

NO_EVIDENCE_ANSWER = ("I could not retrieve any evidence for that question. Add documents to this knowledge base, "
                      "or relax the metadata filters, then ask again.")


LEGACY_LEAD = "The model could not be reached, so here is the strongest retrieved evidence:"


def extractive_answer(evidence: Sequence["EvidenceItem | Mapping[str, Any]"], lead: str = LEGACY_LEAD) -> dict[str, Any]:
    items = [as_evidence(e) for e in evidence]
    if not items:
        return {"answer": NO_EVIDENCE_ANSWER, "citations": [], "confidence": 0, "used_fallback": True}
    top = items[:3]
    body = "\n\n".join(f"[{i}] {' '.join(split_sentences(item.text)[:2])}" for i, item in enumerate(top, 1))
    return {"answer": f"{lead}\n\n{body}",
            "citations": list(range(1, len(top) + 1)), "confidence": 0.3, "used_fallback": True}
