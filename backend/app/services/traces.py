"""The one trace writer for every feature (assistant, studio, evaluation). Does not commit.

status: "error" on failure (or an errored node), else "warning" when the LLM fell back, else "ok".
Traces never hold the API key or chunk text: see _clean()."""

import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Trace
from app.repositories.scope import WorkspaceScope
from app.repositories.traces import TraceRepository
from app.services.llm.service import GenerationResult, trace_fields

FORBIDDEN_KEYS = {"text", "snippet", "evidence", "candidates", "api_key", "llm_api_key", "authorization"}


def _clean(value: Any, secret: str) -> Any:
    if isinstance(value, str):
        return value.replace(secret, "[redacted]") if secret else value
    if isinstance(value, Mapping):
        return {k: _clean(v, secret) for k, v in value.items() if str(k).lower() not in FORBIDDEN_KEYS}
    if isinstance(value, (list, tuple)):
        return [_clean(v, secret) for v in value]
    return value


async def write_trace(
    session: AsyncSession,
    scope: WorkspaceScope,
    *,
    kind: Literal["assistant", "studio", "evaluation"],
    query: str,
    knowledge_base_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    timings: Mapping[str, int] | None = None,  # total, retrieval, rerank, generation (ms)
    candidate_count: int = 0,
    evidence_count: int = 0,
    retries: int = 0,
    nodes: Sequence[Mapping[str, Any]] = (),
    config: Mapping[str, Any] | None = None,
    models: Mapping[str, Any] | None = None,
    classification: Mapping[str, Any] | None = None,
    subqueries: Sequence[str] = (),
    outcome: str | None = None,
    error: str | None = None,  # set only for a failure
    llm: GenerationResult | None = None,
) -> Trace:
    timings = timings or {}
    fields = trace_fields(llm) if llm else {}
    failed = error is not None or any(n.get("status") == "error" for n in nodes)
    if failed and error is None:
        error = next((str(n.get("detail") or "") for n in nodes if n.get("status") == "error"), "")
    status = "error" if failed else fields.get("status", "ok")
    values = {
        "query": query,
        "nodes": list(nodes),
        "config": dict(config) if config is not None else None,
        "models": {**(models or {}), **fields.get("models", {})},
        "classification": dict(classification) if classification else None,
        "subqueries": list(subqueries),
        "outcome": outcome,
        "error": error if failed else fields.get("error"),
    }
    secret = get_settings().llm_api_key.get_secret_value()
    return await TraceRepository(session, scope).add(
        kind=kind, status=status, knowledge_base_id=knowledge_base_id, conversation_id=conversation_id,
        total_ms=timings.get("total", 0), retrieval_ms=timings.get("retrieval", 0), rerank_ms=timings.get("rerank", 0),
        generation_ms=timings.get("generation") or fields.get("generation_ms", 0), candidate_count=candidate_count, evidence_count=evidence_count,
        retries=retries, created_date=datetime.now(UTC), **{k: _clean(v, secret) for k, v in values.items()})
