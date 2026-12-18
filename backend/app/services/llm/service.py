"""The answer service: LLM answer when the provider is configured and works, extractive answer otherwise.
Provider problems never reach the caller: they become the extractive answer plus a `fallback_reason`.
HEURISTIC parts: the extractive answer is rule-built from evidence; "grounded" only means a valid citation exists."""

import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.services.llm.answer import Provider, generate_grounded_answer
from app.services.llm.errors import (
    LLMAuthError,
    LLMBadResponse,
    LLMConnectionError,
    LLMError,
    LLMNotConfigured,
    LLMOutputError,
    LLMRateLimited,
    LLMRequestRefused,
    LLMTimeout,
)
from app.services.llm.extractive import extractive_answer
from app.services.llm.prompts import EvidenceItem
from app.services.llm.provider import LLMClient

log = logging.getLogger(__name__)

FALLBACK_REASONS = ("none", "not_configured", "auth_failed", "rate_limited", "timeout", "bad_output", "provider_error")
_LEADS = {
    "not_configured": "No language model is configured, so here is the strongest retrieved evidence:",
    "auth_failed": "The language model rejected the API key, so here is the strongest retrieved evidence:",
    "rate_limited": "The language model is rate limited, so here is the strongest retrieved evidence:",
    "timeout": "The language model timed out, so here is the strongest retrieved evidence:",
    "bad_output": "The language model returned an unusable answer, so here is the strongest retrieved evidence:",
    "provider_error": "The language model request failed, so here is the strongest retrieved evidence:",
}
# used only when there was no HTTP response; the reason code stays provider_error
_UNREACHABLE_LEAD = "The language model could not be reached, so here is the strongest retrieved evidence:"


@dataclass(frozen=True)
class GenerationResult:
    answer: str
    citations: list[int]  # evidence numbers, 1-based
    used_llm: bool
    fallback_reason: str  # one of FALLBACK_REASONS; "none" when the LLM answered
    generation_ms: int
    model: str | None  # the model that answered; None for the extractive answer
    dropped_citations: int
    confidence: float | None = None
    grounded: bool = True  # False: the LLM answer has no valid citation ("ungrounded")

    def as_graph_output(self) -> dict[str, Any]:
        """The shape the graph's generate node expects."""
        return {"answer": self.answer, "citations": self.citations, "confidence": self.confidence,
                "used_fallback": not self.used_llm}


def _reason(error: BaseException) -> str:
    if isinstance(error, LLMNotConfigured):
        return "not_configured"
    if isinstance(error, LLMAuthError):
        return "auth_failed"
    if isinstance(error, LLMRateLimited):
        return "rate_limited"
    if isinstance(error, LLMTimeout):
        return "timeout"
    if isinstance(error, LLMOutputError) or (isinstance(error, LLMBadResponse) and not isinstance(error, LLMRequestRefused)):
        return "bad_output"
    return "provider_error"  # LLMProviderError, LLMRequestRefused (e.g. unknown model) and anything unexpected


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


async def generate_answer(question: str, evidence: Sequence["EvidenceItem | Mapping[str, Any]"],
                          provider: Provider | None = None) -> GenerationResult:
    """Never raises for provider problems. `provider` defaults to an LLMClient built from the settings."""
    started = time.perf_counter()
    reason = "none"
    unreachable = False
    try:
        provider = provider or LLMClient.from_settings()
        if hasattr(provider, "is_configured") and not provider.is_configured():
            raise LLMNotConfigured("LLM is not configured.")
        out = await generate_grounded_answer(provider, question, evidence)
        return GenerationResult(answer=out.answer, citations=out.citations, used_llm=True, fallback_reason="none",
                                generation_ms=_ms(started), model=out.model, dropped_citations=out.dropped_citations,
                                confidence=out.confidence, grounded=out.grounded)
    except Exception as error:  # noqa: BLE001 - provider problems become the extractive answer
        reason = _reason(error)
        unreachable = isinstance(error, LLMConnectionError)
        if not isinstance(error, LLMError):  # a bug, not a provider problem: still answer, but leave a trace in the log
            log.error("Unexpected error in the LLM answer path (%s); using the extractive answer", type(error).__name__)
    fallback = extractive_answer(evidence, _UNREACHABLE_LEAD if unreachable else _LEADS[reason])
    return GenerationResult(answer=fallback["answer"], citations=fallback["citations"], used_llm=False,
                            fallback_reason=reason, generation_ms=_ms(started), model=None, dropped_citations=0,
                            confidence=fallback["confidence"], grounded=bool(fallback["citations"]))


def trace_fields(result: GenerationResult) -> dict[str, Any]:
    """Values for the existing traces columns (no migration): generation_ms, models (JSONB), status, error (text)."""
    return {
        "generation_ms": result.generation_ms,
        "models": {"llm": result.model, "llm_used": result.used_llm, "llm_fallback_reason": result.fallback_reason},
        "status": "ok" if result.used_llm else "warning",
        "error": None if result.used_llm else f"LLM fallback used: {result.fallback_reason}",
    }
