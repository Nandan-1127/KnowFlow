"""Pipeline Studio experiments. One query, 2 to 4 retrieval variants, compared side by side.

Per variant: resolve the knowledge base (the parent, or a hidden shadow KB when chunking/embedding differ),
run ONE retrieve() with the variant's settings, record the ranking and timings. A failing variant records its error and
the others carry on. If a shadow KB is still building, the experiment is stored as "preparing" and a background task
finishes it. Heuristic, not a quality measure: see NOTES."""

import copy
import logging
import uuid
from time import perf_counter_ns
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Chunk, Experiment, Trace
from app.repositories.chunks import ChunkRepository
from app.repositories.experiments import ExperimentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.scope import NotInWorkspace, WorkspaceScope, open_scope
from app.repositories.traces import TraceRepository
from app.schemas.experiment import ExperimentCreate
from app.schemas.rag import rerank_mode
from app.services.rag.filters import filter_clauses, make_filters
from app.services.rag.retrieval import RetrievedChunk, retrieve
from app.services.storage import Storage
from app.services.studio.shadow import ensure_variant_kb, variant_status, wait_for_variant
from app.services.traces import write_trace

log = logging.getLogger("uvicorn.error")

TOP_N = 3  # best_variant = mean of the top 3
NOTES = (
    "Heuristic comparison, not a quality measure: best_variant is the variant whose top 3 results have the highest mean "
    "(rerank_score, else score). Score scales differ between dense, BM25, hybrid and RRF and between reranked and "
    "plain results. Timings are measured wall-clock on this machine; total_ms leaves out shadow-KB build time. Studio "
    "runs one retrieval per variant: rerank_top_k, max_retries and query_transform are stored but not used. "
    "Reranking is the lexical heuristic, not a neural model. No answer is generated."
)


_RERANK_WORDS = {"none": "no rerank", "heuristic-rerank": "rerank (heuristic)", "cross-encoder": "rerank (cross-encoder)"}


def variant_label(cfg: dict[str, Any]) -> str:
    """Same label rule as legacy (spec d). It leaves out chunking and top_k, so two variants can share a label."""
    return f"{cfg['embedding_model']} · {cfg['retrieval_method']} · {_RERANK_WORDS[rerank_mode(cfg)]}"


def mean_top_score(ranking: list[dict[str, Any]]) -> float | None:
    top = [r["rerank_score"] if r["rerank_score"] is not None else r["score"] for r in ranking[:TOP_N]]
    return round(sum(top) / len(top), 3) if top else None


def choose_best(results: list[dict[str, Any]]) -> int | None:
    """Index of the highest mean_top_score among variants that finished with at least one result; ties keep the first."""
    best: int | None = None
    for i, r in enumerate(results):
        if r["status"] == "done" and r["mean_top_score"] is not None and (
                best is None or r["mean_top_score"] > results[best]["mean_top_score"]):
            best = i
    return best


def experiment_status(results: list[dict[str, Any]]) -> str:
    if any(r.get("status") == "preparing" for r in results):
        return "preparing"
    return "failed" if results and all(r.get("status") == "error" for r in results) else "completed"


async def trace_id_for(db: AsyncSession, scope: WorkspaceScope, experiment_id: uuid.UUID) -> uuid.UUID | None:
    """The studio trace is linked through its config (no column on either table)."""
    rows = await TraceRepository(db, scope).list(
        Trace.kind == "studio", Trace.config["experiment_id"].astext == str(experiment_id), limit=1)
    return rows[0].id if rows else None


def _entry(index: int, cfg: dict[str, Any], kb_id: uuid.UUID) -> dict[str, Any]:
    return {"index": index, "label": variant_label(cfg), "status": "preparing", "error": None, "is_best": False,
            "knowledge_base_id": str(kb_id), "is_shadow": False, "config": cfg, "retrieval_ms": None,
            "rerank_ms": None, "total_ms": None, "candidate_pool": None, "result_count": None,
            "mean_top_score": None, "ranking": []}


def _ranking(rows: list[RetrievedChunk]) -> list[dict[str, Any]]:
    return [{"rank": r.rank, "chunk_id": str(r.chunk_id), "document_id": str(r.document_id),
             "document_name": r.document_name, "page": r.page, "section": r.section, "chunk_index": r.chunk_index,
             "score": float(r.score), "rerank_score": None if r.rerank_score is None else float(r.rerank_score),
             "original_rank": r.original_rank or r.rank, "new_rank": r.new_rank or r.rank,
             "reranked": r.reranker is not None, "reranker": r.reranker} for r in rows]


async def _run_variant(db: AsyncSession, scope: WorkspaceScope, query: str, entry: dict[str, Any]) -> None:
    """Fills `entry` in place. Never raises: an error is recorded on the variant. A savepoint keeps the session usable."""
    cfg, kb_id = entry["config"], uuid.UUID(entry["knowledge_base_id"])
    started = perf_counter_ns()
    try:
        if entry["is_shadow"] and cfg["filters"]["document_ids"]:
            raise ValueError("Document filters cannot be applied to a chunking/embedding variant: its document ids differ.")
        filters = make_filters(**cfg["filters"])
        async with db.begin_nested():
            rows = await retrieve(db, scope, kb_id, query, cfg["retrieval_method"], cfg["top_k"], filters,
                                  rerank_mode(cfg))
            pool = await ChunkRepository(db, scope).count(Chunk.knowledge_base_id == kb_id, *filter_clauses(filters))
    except Exception as exc:  # one bad variant must not fail the experiment
        entry.update(status="error", error=f"{type(exc).__name__}: {exc}"[:600],
                     total_ms=(perf_counter_ns() - started) // 1_000_000)
        return
    wall = (perf_counter_ns() - started) / 1_000_000
    rerank_ms = int(round(rows[0].rerank_ms or 0)) if rows else 0
    ranking = _ranking(rows)
    entry.update(status="done", error=None, ranking=ranking, result_count=len(ranking), candidate_pool=pool,
                 mean_top_score=mean_top_score(ranking), rerank_ms=rerank_ms,
                 retrieval_ms=max(0, int(round(wall)) - rerank_ms), total_ms=int(round(wall)))


def _node(entry: dict[str, Any]) -> dict[str, Any]:
    ok = entry["status"] == "done"
    detail = f"{entry['result_count']} results, mean top-3 {entry['mean_top_score']}" if ok else entry["error"]
    return {"id": f"variant-{entry['index'] + 1}", "label": entry["label"], "status": "ok" if ok else "error",
            "duration_ms": entry["total_ms"] or 0, "detail": detail, "transition": None,
            "retrieval_ms": entry["retrieval_ms"] or 0, "rerank_ms": entry["rerank_ms"] or 0,
            "result_count": entry["result_count"] or 0, "mean_top_score": entry["mean_top_score"],
            "knowledge_base_id": entry["knowledge_base_id"], "is_shadow": entry["is_shadow"]}


async def _finish(db: AsyncSession, scope: WorkspaceScope, row: Experiment, results: list[dict[str, Any]]) -> None:
    """Runs every variant still "preparing", picks best_variant, writes the studio trace, saves. Does not commit."""
    exp_id, kb_id, query = row.id, row.knowledge_base_id, row.query
    started = perf_counter_ns()
    for entry in results:
        if entry["status"] == "preparing":
            await _run_variant(db, scope, query, entry)
    best = choose_best(results)
    for i, entry in enumerate(results):
        entry["is_best"] = i == best
    total_ms = (perf_counter_ns() - started) // 1_000_000
    done = [r for r in results if r["status"] == "done"]
    await write_trace(
        db, scope, kind="studio", query=query, knowledge_base_id=kb_id,
        timings={"total": total_ms, "retrieval": sum(r["retrieval_ms"] for r in done),
                 "rerank": sum(r["rerank_ms"] for r in done)},
        candidate_count=sum(r["candidate_pool"] for r in done), evidence_count=sum(r["result_count"] for r in done),
        nodes=[_node(r) for r in results],
        config={"experiment_id": str(exp_id), "variants": [r["config"] for r in results]},
        models={"embedding_models": sorted({r["config"]["embedding_model"] for r in results})},
        outcome=f"{len(done)} of {len(results)} variants finished; best: "
                f"{results[best]['label'] if best is not None else 'none'}")
    await ExperimentRepository(db, scope).update(
        exp_id, results=results, best_variant=results[best]["label"] if best is not None else None,
        total_ms=total_ms, notes=NOTES)


async def create_experiment(
    db: AsyncSession, scope: WorkspaceScope, user_id: uuid.UUID, maker: async_sessionmaker[AsyncSession],
    storage: Storage, body: ExperimentCreate, background: BackgroundTasks | None = None,
) -> Experiment:
    """Raises NotInWorkspace for a knowledge base that is not the caller's (or is a hidden shadow)."""
    kbs = KnowledgeBaseRepository(db, scope)
    parent = await kbs.require(body.knowledge_base_id)
    if parent.is_shadow:
        raise NotInWorkspace("shadow knowledge bases are not addressable")
    parent_id, workspace_id = parent.id, scope.workspace_id
    base = (parent.chunking_strategy, parent.chunk_size, parent.chunk_overlap, parent.embedding_model)

    entries: list[dict[str, Any]] = []
    for i, variant in enumerate(body.variants):
        cfg = variant.model_dump(mode="json")
        strategy, size, overlap = (variant.chunking_strategy or base[0], variant.chunk_size or base[1],
                                   base[2] if variant.chunk_overlap is None else variant.chunk_overlap)
        model = variant.embedding_model if "embedding_model" in variant.model_fields_set else base[3]
        cfg.update(chunking_strategy=strategy, chunk_size=size, chunk_overlap=overlap, embedding_model=model)
        entry = _entry(i, cfg, parent_id)
        try:
            made = await ensure_variant_kb(db, scope, user_id, maker, storage, parent_id, strategy, size, overlap,
                                           model, background=background)
            entry.update(knowledge_base_id=str(made.kb.id), is_shadow=bool(made.kb.is_shadow))
            if made.kb.is_shadow:  # the parent is ready by definition: one failed document there must not fail it
                state = await variant_status(db, scope, made.kb.id)
                if state["status"] == "failed":
                    entry.update(status="error", error=(state["error"] or "The variant knowledge base failed to build.")[:300])
        except Exception as exc:  # ShadowError (bad settings, too many documents), storage errors
            await db.rollback()
            entry.update(status="error", error=f"{type(exc).__name__}: {exc}"[:600])
        entries.append(entry)

    building = False
    for entry in entries:
        if entry["status"] == "preparing" and entry["is_shadow"]:
            building = building or (await variant_status(db, scope, uuid.UUID(entry["knowledge_base_id"])))["status"] == "building"
    row = await ExperimentRepository(db, scope).add(
        knowledge_base_id=parent_id, name=body.name, query=body.query, configs=[e["config"] for e in entries],
        results=copy.deepcopy(entries), best_variant=None, total_ms=None, notes=NOTES)
    if building:
        await db.commit()
        if background is not None:
            background.add_task(complete_experiment, maker, user_id, workspace_id, row.id)
        return row
    await _finish(db, scope, row, entries)
    await db.commit()
    return row


async def complete_experiment(maker: async_sessionmaker[AsyncSession], user_id: uuid.UUID, workspace_id: uuid.UUID,
                              experiment_id: uuid.UUID) -> None:
    """Background: waits for the shadow builds (fresh sessions), then runs the variants. Never leaves "preparing"."""
    results: list[dict[str, Any]] = []
    try:
        async with maker() as db:
            row = await ExperimentRepository(db, await open_scope(db, user_id, workspace_id)).get(experiment_id)
            if row is None:  # deleted while preparing
                return
            results = copy.deepcopy(row.results)
        for entry in results:
            if entry["status"] == "preparing" and entry["is_shadow"]:
                state = await wait_for_variant(maker, user_id, workspace_id, uuid.UUID(entry["knowledge_base_id"]))
                if state["status"] != "ready":
                    entry.update(status="error", error=(state["error"] or (
                        "The variant knowledge base did not finish building." if state["status"] == "building"
                        else "The variant knowledge base failed to build."))[:300])
        reason = None
    except Exception as exc:
        log.exception("experiment %s: preparing failed", experiment_id)
        reason = f"{type(exc).__name__}: {exc}"[:300]
    try:
        async with maker() as db:
            scope = await open_scope(db, user_id, workspace_id)
            row = await ExperimentRepository(db, scope).get(experiment_id)
            if row is None:
                return
            results = results or copy.deepcopy(row.results)
            if reason:
                for entry in results:
                    if entry["status"] == "preparing":
                        entry.update(status="error", error=f"Experiment could not be completed: {reason}")
            await _finish(db, scope, row, results)
            await db.commit()
    except Exception:
        log.exception("experiment %s: could not be completed", experiment_id)
