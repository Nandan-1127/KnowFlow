"""The 8c flow as a LangGraph StateGraph. HEURISTIC routing, same as the machine: every node calls the shared
`step_*` function in machine.py, so no logic is duplicated here. Only the wiring (nodes, conditional edges, state
load/save) lives in this file.

Node names are the machine's base names; the trace ids keep the legacy retry suffixes (retrieve_retry_1, ...).
Graph state holds plain data only (candidates as dicts) so a checkpointer can store it. The retriever, the answer
generator and the history are passed per call in the run config (`configurable`), not in the state.
Checkpointer: MemorySaver by default, thread_id = conversation_id (Postgres checkpointer deferred).
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.services.graph.machine import (
    AnswerGenerator,
    Candidate,
    GraphResult,
    Retriever,
    Run,
    _max_retries,
    _now,
    step_assess,
    step_classify,
    step_decompose,
    step_finalize,
    step_generate,
    step_rerank,
    step_retrieve,
    step_rewrite,
    step_rewrite_retry,
)
from app.services.graph.node_impls import NodeImpls
from app.services.graph.state import GraphState

NODES = ("rewrite_query", "classify_query", "decompose_query", "retrieve", "rerank", "assess", "rewrite_retry",
         "generate", "finalize")


class FlowState(TypedDict, total=False):
    # the GraphState fields (state.py)
    original_query: str
    query: str
    rewritten: bool
    subqueries: list[str]
    retries: int
    classification: dict | None
    assessment: dict | None
    nodes: list[dict]  # the trace, with per-node duration_ms
    # the rest of one run's working values (what the machine keeps in GraphResult / Run)
    config: dict
    current: dict
    attempt: int
    max_retries: float
    started_ns: int
    retrieved: bool
    done: bool
    found: list[dict]
    ranked: list[dict]
    attempt_evidence: list[dict]
    evidence: list[dict]
    candidates: list[dict]
    outcome: str
    answer: str | None
    citations: list
    confidence: float | None
    used_fallback: bool
    timings: dict


def initial_state(query: str, config: Mapping[str, Any] | None) -> FlowState:
    config = dict(config or {})
    return {
        "original_query": query, "query": query, "rewritten": False, "subqueries": [], "retries": 0,
        "classification": None, "assessment": None, "nodes": [], "config": config, "current": dict(config),
        "attempt": 0, "max_retries": _max_retries(config), "started_ns": _now(), "retrieved": False, "done": False,
        "found": [], "ranked": [], "attempt_evidence": [], "evidence": [], "candidates": [], "outcome": "retrieved",
        "answer": None, "citations": [], "confidence": None, "used_fallback": False,
        "timings": {"total": 0, "retrieval": 0, "rerank": 0, "generation": 0},
    }


def _cands(rows: Sequence[Mapping[str, Any]]) -> list[Candidate]:
    return [Candidate(**row) for row in rows]


def _load(s: FlowState, config: RunnableConfig) -> Run:
    conf = config["configurable"]
    state = GraphState(original_query=s["original_query"], query=s["query"], rewritten=s["rewritten"],
                       subqueries=list(s["subqueries"]), retries=s["retries"], classification=s["classification"],
                       assessment=s["assessment"], nodes=[dict(n) for n in s["nodes"]])
    result = GraphResult(state=state, outcome=s["outcome"], evidence=_cands(s["evidence"]),
                         candidates=_cands(s["candidates"]), answer=s["answer"], citations=list(s["citations"]),
                         confidence=s["confidence"], used_fallback=s["used_fallback"], timings=dict(s["timings"]))
    return Run(result, dict(s["config"]), conf["retriever"], conf.get("generate_answer"), s["started_ns"],
               current=dict(s["current"]), attempt=s["attempt"], max_retries=s["max_retries"],
               found=_cands(s["found"]), ranked=_cands(s["ranked"]), attempt_evidence=_cands(s["attempt_evidence"]),
               impls=conf.get("impls") or NodeImpls())


def _dump(run: Run, **flags: Any) -> FlowState:
    st, r = run.state, run.result
    return {
        "query": st.query, "rewritten": st.rewritten, "subqueries": st.subqueries, "retries": st.retries,
        "classification": st.classification, "assessment": st.assessment, "nodes": st.nodes,
        "current": run.current, "attempt": run.attempt,
        "found": [asdict(c) for c in run.found], "ranked": [asdict(c) for c in run.ranked],
        "attempt_evidence": [asdict(c) for c in run.attempt_evidence],
        "evidence": [asdict(c) for c in r.evidence], "candidates": [asdict(c) for c in r.candidates],
        "outcome": r.outcome, "answer": r.answer, "citations": r.citations, "confidence": r.confidence,
        "used_fallback": r.used_fallback, "timings": r.timings, **flags,
    }


async def _rewrite_query(s: FlowState, config: RunnableConfig) -> FlowState:
    run = _load(s, config)
    await step_rewrite(run, config["configurable"].get("history") or ())
    return _dump(run)


async def _classify_query(s: FlowState, config: RunnableConfig) -> FlowState:
    run = _load(s, config)
    await step_classify(run)
    return _dump(run)


async def _decompose_query(s: FlowState, config: RunnableConfig) -> FlowState:
    run = _load(s, config)
    await step_decompose(run)
    return _dump(run)


async def _retrieve(s: FlowState, config: RunnableConfig) -> FlowState:
    run = _load(s, config)
    return _dump(run, retrieved=await step_retrieve(run))


async def _rerank(s: FlowState, config: RunnableConfig) -> FlowState:
    run = _load(s, config)
    await step_rerank(run)
    return _dump(run)


async def _assess(s: FlowState, config: RunnableConfig) -> FlowState:
    run = _load(s, config)
    return _dump(run, done=await step_assess(run))


async def _rewrite_retry(s: FlowState, config: RunnableConfig) -> FlowState:
    run = _load(s, config)
    await step_rewrite_retry(run)
    return _dump(run)


async def _generate(s: FlowState, config: RunnableConfig) -> FlowState:
    run = _load(s, config)
    await step_generate(run)
    return _dump(run)


async def _finalize(s: FlowState, config: RunnableConfig) -> FlowState:
    run = _load(s, config)
    await step_finalize(run)
    return _dump(run)


def _after_retrieve(s: FlowState) -> str:
    # direct route, or the legacy "no max_retries -> no retrieval" quirk: straight to generate
    return "rerank" if s["retrieved"] else "generate"


def _after_assess(s: FlowState) -> str:
    return "generate" if s["done"] else "rewrite_retry"


def build_graph() -> StateGraph:
    g = StateGraph(FlowState)
    for name, fn in zip(NODES, (_rewrite_query, _classify_query, _decompose_query, _retrieve, _rerank, _assess,
                                _rewrite_retry, _generate, _finalize), strict=True):
        g.add_node(name, fn)
    g.add_edge(START, "rewrite_query")
    g.add_edge("rewrite_query", "classify_query")
    g.add_edge("classify_query", "decompose_query")
    g.add_edge("decompose_query", "retrieve")
    g.add_conditional_edges("retrieve", _after_retrieve, {"rerank": "rerank", "generate": "generate"})
    g.add_edge("rerank", "assess")
    g.add_conditional_edges("assess", _after_assess, {"generate": "generate", "rewrite_retry": "rewrite_retry"})
    g.add_edge("rewrite_retry", "retrieve")
    g.add_edge("generate", "finalize")
    g.add_edge("finalize", END)
    return g


def compile_graph(checkpointer: Any = None):
    """Compiled graph. Default checkpointer: MemorySaver (in-process, lost on restart)."""
    return build_graph().compile(checkpointer=checkpointer if checkpointer is not None else MemorySaver())


async def run_graph(
    graph: Any,
    query: str,
    *,
    retriever: Retriever,
    conversation_id: str | None = None,
    history: Sequence[Mapping[str, Any]] = (),
    config: Mapping[str, Any] | None = None,
    generate_answer: AnswerGenerator | None = None,
    impls: NodeImpls | None = None,
) -> GraphResult:
    """Same signature idea as machine.orchestrate(); thread_id = conversation_id."""
    impls = impls or NodeImpls()
    thread_id = conversation_id or str(uuid.uuid4())
    final = await graph.ainvoke(
        initial_state(query, config),
        {"configurable": {"thread_id": thread_id, "retriever": retriever, "generate_answer": generate_answer,
                          "history": list(history), "impls": impls}})
    run = _load(final, {"configurable": {"retriever": retriever}})
    return run.result
