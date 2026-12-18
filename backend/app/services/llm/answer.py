"""Grounded answer: one provider call (plus ONE repair call if the reply is not parseable), then server-side checks.
Citations are validated against the retrieved set; invalid ones are dropped and counted. An answer with no valid
citation is marked ungrounded. HEURISTIC check: a valid number proves the model pointed at a retrieved passage, not that
the passage supports the claim."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.services.llm.errors import LLMOutputError
from app.services.llm.jsonparse import extract_json_object
from app.services.llm.prompts import REPAIR_USER, EvidenceItem, as_evidence, build_answer_messages
from app.services.llm.provider import LLMResult


class Provider(Protocol):
    async def complete(self, messages: Sequence[Mapping[str, str]], *, max_tokens: int | None = None) -> LLMResult: ...


@dataclass(frozen=True)
class AnswerResult:
    answer: str
    citations: list[int]  # valid evidence numbers (1-based, as numbered in the prompt), sorted, unique
    cited_chunk_ids: list[str]
    confidence: float | None
    grounded: bool  # False = "ungrounded": no valid citation
    dropped_citations: int  # cited ids that were not in the retrieved set
    repaired: bool  # the repair call was needed
    model: str
    latency_ms: int  # all calls together
    calls: int
    usage: dict[str, Any] | None = None
    used_fallback: bool = False
    status: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "status", "grounded" if self.grounded else "ungrounded")

    def as_graph_output(self) -> dict[str, Any]:
        """The shape the graph's generate node expects."""
        return {"answer": self.answer, "citations": self.citations, "confidence": self.confidence,
                "used_fallback": self.used_fallback}


def _citation_number(raw: Any, ids: dict[str, int], count: int) -> int | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, str):
        text = raw.strip().strip("[]").strip()
        if text in ids:
            return ids[text]
        try:
            raw = float(text)
        except ValueError:
            return None
    if isinstance(raw, (int, float)) and math.isfinite(raw) and float(raw).is_integer() and 1 <= raw <= count:
        return int(raw)
    return None


def _parse(text: str) -> dict | None:
    data = extract_json_object(text)
    if data is None or not isinstance(data.get("answer"), str) or not data["answer"].strip():
        return None
    return data


async def generate_grounded_answer(provider: Provider, question: str,
                                   evidence: Sequence["EvidenceItem | Mapping[str, Any]"],
                                   *, max_tokens: int | None = None) -> AnswerResult:
    """Raises LLM* provider errors unchanged, and LLMOutputError when the reply is unusable after the repair call."""
    items = [as_evidence(e) for e in evidence]
    messages = build_answer_messages(question, items)
    first = await provider.complete(messages, max_tokens=max_tokens)
    data, last, calls, repaired = _parse(first.text), first, 1, False
    latency = first.latency_ms
    if data is None:
        repaired, calls = True, 2
        last = await provider.complete(
            [*messages, {"role": "assistant", "content": first.text}, {"role": "user", "content": REPAIR_USER}],
            max_tokens=max_tokens)
        latency += last.latency_ms
        data = _parse(last.text)
        if data is None:
            raise LLMOutputError("The model did not return the requested JSON answer, also after one repair attempt.")

    ids = {item.chunk_id: n for n, item in enumerate(items, 1) if item.chunk_id}
    raw = data.get("citations")
    raw_list = raw if isinstance(raw, list) else []
    valid: set[int] = set()
    dropped = 0
    seen_invalid: list[Any] = []
    for entry in raw_list:
        number = _citation_number(entry, ids, len(items))
        if number is None:
            if entry not in seen_invalid:  # the same bad id twice is one dropped citation
                seen_invalid.append(entry)
                dropped += 1
        else:
            valid.add(number)
    numbers = sorted(valid)
    confidence = data.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not math.isfinite(confidence):
        confidence = None
    else:
        confidence = round(min(1.0, max(0.0, float(confidence))), 2)
    return AnswerResult(answer=data["answer"].strip(), citations=numbers,
                        cited_chunk_ids=[items[n - 1].chunk_id for n in numbers], confidence=confidence,
                        grounded=bool(numbers), dropped_citations=dropped, repaired=repaired, model=last.model,
                        latency_ms=latency, calls=calls, usage=last.usage)
