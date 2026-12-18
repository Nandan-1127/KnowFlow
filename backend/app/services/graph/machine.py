"""1:1 port of the legacy orchestrate() as a plain state machine. The per-node `step_*` functions below are shared with
the LangGraph version (services/graph/build.py); nothing is duplicated. HEURISTIC: rule-based routing, retrieval retries
and evidence check; only the injected answer generator may be a language model.

The retriever and the generator are injected:
    retriever(query, config) -> RetrievalResult          (async; a new config object is passed on each attempt)
    generate_answer(payload) -> {answer, citations, confidence, used_fallback}   (async, optional)

Legacy quirks are kept on purpose (see the graph parity notes): a missing max_retries means NO retrieval at all."""

import asyncio
import math
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from app.schemas.rag import rerank_mode
from app.services.graph.node_impls import NodeImpls
from app.services.graph.nodes_query import JS_WS
from app.services.graph.state import GraphState, TraceNode
from app.services.rag.evidence import assess_evidence
from app.services.rag.rerank_cross import get_cross_reranker
from app.services.rag.rerank_heuristic import rerank_heuristic
from app.services.rag.rerank_types import CROSS_LABEL, HEURISTIC_LABEL, RerankCandidate
from app.services.rag.text import js_round, tokenize

RERANK_LABEL = "Heuristic rerank"  # legacy said "Cross-encoder rerank", but it is a lexical heuristic
RERANK_NODE_LABELS = {HEURISTIC_LABEL: "Heuristic rerank", CROSS_LABEL: "Cross-encoder rerank"}


@dataclass(frozen=True)
class Candidate:
    chunk_id: str
    text: str
    score: float
    rerank_score: float | None = None
    original_rank: int | None = None
    new_rank: int | None = None
    reranker: str | None = None  # exact label of the reranker that scored it; None when not reranked


@dataclass(frozen=True)
class RetrievalResult:
    candidates: Sequence[Candidate]
    pool_size: int


Retriever = Callable[[str, dict[str, Any]], Awaitable[RetrievalResult]]
AnswerGenerator = Callable[[dict[str, Any]], Awaitable[Mapping[str, Any]]]


@dataclass
class GraphResult:
    state: GraphState
    outcome: str = "retrieved"
    evidence: list[Candidate] = field(default_factory=list)
    candidates: list[Candidate] = field(default_factory=list)
    answer: str | None = None
    citations: list[Any] = field(default_factory=list)
    confidence: float | None = None
    used_fallback: bool = False
    timings: dict[str, int] = field(default_factory=lambda: {"total": 0, "retrieval": 0, "rerank": 0, "generation": 0})


def _now() -> int:
    return time.perf_counter_ns()  # monotonic, finer than time.monotonic() on Windows


def _ms(started: int) -> int:
    return (_now() - started) // 1_000_000


def _js_number(config: Mapping[str, Any], key: str) -> float:
    """JS Number(config[key]): a missing key is NaN, null is 0."""
    if key not in config:
        return math.nan
    value = config[key]
    if value is None or (isinstance(value, str) and not value.strip(JS_WS)):
        return 0
    try:
        return float(value)
    except (TypeError, ValueError):
        return math.nan


def _count(config: Mapping[str, Any], key: str) -> int:
    """JS Number(config[key]) as used with `|| default`: 0 means "not set"."""
    n = _js_number(config, key)
    return int(n) if math.isfinite(n) else 0


def _max_retries(config: Mapping[str, Any]) -> float:
    n = _js_number(config, "max_retries")
    return math.nan if math.isnan(n) else max(0, min(4, n))


def _truncate(text: object, limit: int) -> str:
    value = str(text or "").strip(JS_WS)
    return f"{value[: limit - 1]}…" if len(value) > limit else value


def _keyword_query(query: str) -> str:
    return " ".join(tokenize(query)) or query


def _add(state: GraphState, node_id: str, label: str, detail: str | None, transition: str | None,
         status: str = "ok", started: int | None = None) -> None:
    node: TraceNode = {"id": node_id, "label": label, "status": status,
                       "duration_ms": 0 if started is None else _ms(started), "detail": detail, "transition": transition}
    state.nodes.append(node)


async def _run(state: GraphState, node_id: str, label: str, step: Callable[[], Awaitable[dict]]) -> None:
    """A node whose failure is recorded (status "error", no transition) instead of ending the run."""
    started = _now()
    try:
        result = await step()
    except Exception as error:  # noqa: BLE001 - same as the legacy run() wrapper
        result = {"status": "error", "detail": str(error)}
    _add(state, node_id, label, result.get("detail"), result.get("transition"), result.get("status", "ok"), started)


@dataclass
class Run:
    """Everything one query run needs besides the trace: injected callables and the retry loop's working values."""
    result: GraphResult
    config: dict[str, Any]
    retriever: Retriever
    generate_answer: AnswerGenerator | None
    started: int
    current: dict[str, Any] = field(default_factory=dict)  # config of the current attempt
    attempt: int = 0
    max_retries: float = math.nan
    found: list[Candidate] = field(default_factory=list)
    ranked: list[Candidate] = field(default_factory=list)
    attempt_evidence: list[Candidate] = field(default_factory=list)
    node_started: int = 0
    impls: NodeImpls = field(default_factory=NodeImpls)  # rule-based

    @property
    def state(self) -> GraphState:
        return self.result.state

    @property
    def route(self) -> str:
        return self.state.classification["route"]

    @property
    def transforms(self) -> bool:
        return self.config.get("query_transform") is not False

    @property
    def suffix(self) -> str:
        return "" if self.attempt == 0 else f"_retry_{self.attempt}"


def new_run(query: str, retriever: Retriever, config: Mapping[str, Any] | None,
            generate_answer: AnswerGenerator | None, impls: NodeImpls | None = None) -> Run:
    config = dict(config or {})
    impls = impls or NodeImpls()
    result = GraphResult(state=GraphState(original_query=query, query=query))
    return Run(result, config, retriever, generate_answer, _now(), current=dict(config),
               max_retries=_max_retries(config), impls=impls)


async def step_rewrite(run: Run, history: Sequence[Mapping[str, Any]]) -> None:
    state, query = run.state, run.state.original_query

    async def rewrite_node() -> dict:
        rewritten = run.impls.rewrite(query, history) if run.transforms else None
        if not history:
            return {"status": "skipped", "detail": "No conversation history", "transition": "classify_query"}
        if not rewritten:
            return {"status": "skipped", "detail": "Query is already standalone", "transition": "classify_query"}
        state.query, state.rewritten = rewritten, True
        return {"detail": f"“{_truncate(query, 60)}” → “{_truncate(rewritten, 60)}”", "transition": "classify_query"}

    await _run(state, "rewrite_query", "Rewrite conversational query", rewrite_node)


async def step_classify(run: Run) -> None:
    state = run.state

    async def classify_node() -> dict:
        c = state.classification = run.impls.classify(state.query)
        transition = {"direct": "generate", "decompose": "decompose_query"}.get(c["route"], "retrieve")
        return {"detail": f"{c['intent']} · complexity {c['complexity']}", "transition": transition}

    await _run(state, "classify_query", "Classify & route query", classify_node)


async def step_decompose(run: Run) -> None:
    state = run.state
    if run.route == "decompose" and run.transforms:
        async def decompose_node() -> dict:
            subqueries = run.impls.decompose(state.query)
            if not subqueries:
                return {"status": "skipped", "detail": "No independent subqueries detected", "transition": "retrieve"}
            state.subqueries = subqueries
            shown = " | ".join(_truncate(s, 26) for s in subqueries)
            return {"detail": f"{len(subqueries)} subqueries · {shown}", "transition": "retrieve"}

        await _run(state, "decompose_query", "Decompose into subqueries", decompose_node)
    else:
        _add(state, "decompose_query", "Decompose into subqueries", "Not required for this query shape", "retrieve",
             "skipped")


async def step_retrieve(run: Run) -> bool:
    """Retrieve for the current attempt. False when nothing was retrieved (router skipped it, or the legacy
    missing-max_retries quirk disables retrieval): the flow then goes straight to generate."""
    state, current = run.state, run.current
    if run.route == "direct":
        _add(state, "retrieve", "Retrieve candidates", "Conversational query — retrieval skipped by the router",
             "generate", "skipped")
        return False
    if not run.attempt <= run.max_retries:  # False when max_retries is NaN (legacy quirk)
        return False
    suffix = run.suffix
    run.node_started = _now()
    merged: dict[str, Candidate] = {}
    pool_size = 0
    for subquery in state.subqueries or [state.query]:  # one after another, as in the legacy loop
        found = await run.retriever(subquery, current)
        pool_size += found.pool_size
        for candidate in found.candidates:
            previous = merged.get(candidate.chunk_id)
            if previous is None or candidate.score > previous.score:
                merged[candidate.chunk_id] = candidate
    run.found = sorted(merged.values(), key=lambda c: -c.score)  # stable: ties keep first seen
    label = "Retrieve candidates" if run.attempt == 0 else f"Retrieve candidates (retry {run.attempt})"
    next_node = f"rerank{suffix}" if rerank_mode(current) != "none" else f"assess{suffix}"
    _add(state, f"retrieve{suffix}", label,
         f"{len(run.found)} candidates from {pool_size} chunks · {current.get('retrieval_method')}", next_node,
         started=run.node_started)
    run.result.timings["retrieval"] += state.nodes[-1]["duration_ms"]
    return True


async def step_rerank(run: Run) -> None:
    state, current, suffix = run.state, run.current, run.suffix
    run.ranked = run.found
    run.node_started = _now()
    mode = rerank_mode(current)
    if mode != "none" and run.found:
        pool = run.found[:30]
        keep = _count(current, "rerank_top_k") or _count(current, "top_k") or 5
        candidates = [RerankCandidate(c.chunk_id, c.text) for c in pool]
        if mode == CROSS_LABEL:  # no fallback: a missing package or model raises and the request fails with the hint
            reranked = await asyncio.to_thread(get_cross_reranker().rerank, state.query, candidates)
            reranked = reranked._replace(hits=reranked.hits[:keep])
        else:
            reranked = await asyncio.to_thread(rerank_heuristic, state.query, candidates, keep)
        by_id = {c.chunk_id: c for c in pool}
        run.ranked = [replace(by_id[h.chunk_id], rerank_score=h.score, original_rank=h.original_rank,
                              new_rank=h.new_rank, reranker=reranked.reranker) for h in reranked.hits]
        moved = sum(1 for c in run.ranked if c.original_rank != c.new_rank)
        _add(state, f"rerank{suffix}", RERANK_NODE_LABELS[reranked.reranker],
             f"{len(run.ranked)} query–chunk pairs scored · {moved} positions changed", f"assess{suffix}",
             started=run.node_started)
        run.result.timings["rerank"] += state.nodes[-1]["duration_ms"]
    else:
        why = "No candidates to rerank" if mode != "none" else "Reranking disabled for this configuration"
        _add(state, f"rerank{suffix}", RERANK_NODE_LABELS.get(mode, RERANK_LABEL), why, f"assess{suffix}", "skipped")
    run.node_started = _now()  # the assess node is timed from here, as in the legacy loop


async def step_assess(run: Run) -> bool:
    """True when the retry loop ends here (evidence sufficient, no retries left, or nothing found)."""
    state, current, result = run.state, run.current, run.result
    result.candidates = run.ranked
    top_k = _count(current, "top_k") or 6
    run.attempt_evidence = run.ranked[:top_k]
    assessment = state.assessment = assess_evidence([asdict(c) for c in run.attempt_evidence], state.query)
    can_retry = run.attempt < run.max_retries
    sufficient = assessment["sufficient"]
    _add(state, f"assess{run.suffix}", "Assess evidence sufficiency",
         f"coverage {int(js_round(assessment['coverage'] * 100))}% over {assessment['evidence_count']} passages · "
         f"{'sufficient' if sufficient else 'insufficient'}",
         "generate" if sufficient or not can_retry else f"rewrite_retry{run.suffix}", started=run.node_started)
    if sufficient or not can_retry or not run.found:
        result.evidence = run.attempt_evidence
        return True
    return False


async def step_rewrite_retry(run: Run) -> None:
    state, current = run.state, run.current
    run.node_started = _now()
    top_k = _count(current, "top_k") or 6
    state.retries += 1
    run.current = {**current, "retrieval_method": "hybrid", "top_k": min(20, top_k + 4),
                   "filters": dict(current.get("filters") or {})}
    if state.retries == 1:
        state.query = _keyword_query(state.query)
    _add(state, f"rewrite_retry{run.suffix}", "Rewrite query for retry",
         "Insufficient evidence — broadening the query and switching to hybrid retrieval", "retrieve",
         started=run.node_started)
    run.attempt += 1


async def step_generate(run: Run) -> None:
    state, result = run.state, run.result
    if run.generate_answer is None:
        _add(state, "generate", "Generate grounded answer", "Generation disabled — retrieval-only comparison",
             "finalize", "skipped")
        return
    generation_started = _now()

    async def generate_node() -> dict:
        out = await run.generate_answer({
            "query": state.query, "original_query": state.original_query,
            "classification": state.classification, "evidence": [asdict(c) for c in result.evidence],
        })
        result.answer = out["answer"]
        result.citations = list(out.get("citations") or [])
        result.confidence = out.get("confidence")
        result.used_fallback = bool(out.get("used_fallback"))
        if result.used_fallback:
            detail = "Extractive fallback (model unavailable)"
        else:
            confidence = "" if result.confidence is None else f" · confidence {result.confidence}"
            detail = f"{len(result.citations)} citations{confidence}"
        return {"detail": detail, "transition": "finalize"}

    await _run(state, "generate", "Generate grounded answer", generate_node)
    result.timings["generation"] = _ms(generation_started)


async def step_finalize(run: Run) -> None:
    state, result = run.state, run.result
    sufficient = bool(state.assessment and state.assessment["sufficient"])
    if run.route == "direct":
        result.outcome = "conversational" if result.answer else "no_evidence"
    elif not result.evidence:
        result.outcome = "no_evidence"
    elif result.answer:
        result.outcome = "answered" if sufficient else "low_confidence"
    else:
        result.outcome = "retrieved" if sufficient else "low_confidence"
    _add(state, "finalize", "Finalize", f"Outcome: {result.outcome}", None)
    result.timings["total"] = _ms(run.started)


async def orchestrate(
    query: str,
    *,
    retriever: Retriever,
    history: Sequence[Mapping[str, Any]] = (),
    config: Mapping[str, Any] | None = None,
    generate_answer: AnswerGenerator | None = None,
) -> GraphResult:
    run = new_run(query, retriever, config, generate_answer)
    await step_rewrite(run, history)
    await step_classify(run)
    await step_decompose(run)
    if await step_retrieve(run):
        while True:
            await step_rerank(run)
            if await step_assess(run):
                break
            await step_rewrite_retry(run)
            await step_retrieve(run)
    await step_generate(run)
    await step_finalize(run)
    return run.result
