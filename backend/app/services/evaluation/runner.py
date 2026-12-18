"""Evaluation run. For each question: retrieve() with the run's config, score at the label level of that
question (labels.py), store everything, write ONE trace of kind "evaluation". Does not commit.

Honest labels: precision, recall, MAP, MRR and nDCG are measured against YOUR labels. Retrieval with
`rerank` is none | heuristic-rerank (lexical, not neural) | cross-encoder (real model, `ml` extra). Embeddings are the KB's active model
(hashed-128 is heuristic feature hashing). The optional LLM judge is an opinion on a 1-5 scale, not a measurement.
At document level a labelled document counts once, at its best-ranked chunk; its later chunks are not relevant hits."""

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import EvaluationDataset, EvaluationRun, KnowledgeBase
from app.repositories.evaluation import RunRepository
from app.repositories.scope import WorkspaceScope
from app.schemas.rag import rerank_mode
from app.services.evaluation.labels import QuestionLabels, resolve_labels
from app.services.llm.errors import JudgeParseError, LLMError
from app.services.llm.judge import build_judge_messages, parse_judge_output
from app.services.llm.provider import LLMClient
from app.services.llm.service import _reason
from app.services.rag.embeddings import ModelLoadError
from app.services.rag.filters import make_filters
from app.services.rag.metrics import KEYS, aggregate_metrics, compute_metrics
from app.services.rag.retrieval import RetrievedChunk, retrieve
from app.services.traces import write_trace

log = logging.getLogger("uvicorn.error")

MAX_K = 20  # legacy: evaluation clamps top_k to 1..20
MAX_JUDGED = 20
JUDGE_STOP_AFTER = 3  # consecutive judge failures; the rest are marked skipped


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _hit(row: RetrievedChunk, labels: QuestionLabels) -> bool:
    return (row.chunk_id if labels.level == "chunk" else row.document_id) in labels.relevant


def _relevance(rows: list[RetrievedChunk], labels: QuestionLabels) -> list[bool]:
    """One flag per row, in rank order. At document level a labelled document counts once (its best-ranked chunk),
    so there are never more hits than labelled documents and no metric can exceed 1. Chunk level: every labelled chunk."""
    if labels.level == "chunk":
        return [_hit(r, labels) for r in rows]
    seen: set = set()
    flags: list[bool] = []
    for row in rows:
        flags.append(_hit(row, labels) and row.document_id not in seen)
        seen.add(row.document_id)
    return flags


def _retrieved(rows: list[RetrievedChunk], labels: QuestionLabels) -> list[dict[str, Any]]:
    return [{"rank": r.rank, "chunk_id": str(r.chunk_id), "document_id": str(r.document_id),
             "document_name": r.document_name, "chunk_index": r.chunk_index, "page": r.page, "section": r.section,
             "score": round(float(r.score), 4), "relevant": relevant,
             "reranker": r.reranker, "original_rank": r.original_rank, "new_rank": r.new_rank,
             "rerank_score": None if r.rerank_score is None else round(float(r.rerank_score), 4),
             "rerank_ms": r.rerank_ms} for r, relevant in zip(rows, _relevance(rows, labels), strict=True)]


def _level(scored: list[dict[str, Any]]) -> str:
    levels = {row["label_level"] for row in scored}
    return levels.pop() if len(levels) == 1 else ("mixed" if levels else "none")


async def _judge(per_question: list[dict[str, Any]], evidence: dict[str, list[dict[str, Any]]],
                 provider: LLMClient) -> dict[str, Any]:
    """Judge up to MAX_JUDGED scored questions that have an expected answer. Never raises; failures go on the row."""
    judged = failed = streak = 0
    scores: list[float] = []
    for row in per_question:
        if row["status"] != "scored" or not row["expected_answer"].strip():
            continue
        if judged + failed >= MAX_JUDGED:
            break
        if streak >= JUDGE_STOP_AFTER:
            row["llm"] = {"error": "judge_stopped_after_repeated_failures"}
            continue
        try:
            result = await provider.complete(build_judge_messages(
                row["question"], row["expected_answer"], evidence.get(row["id"], [])))
            parsed = parse_judge_output(result.text)
            row["llm"] = {"answer": parsed.answer, "score": parsed.score, "reason": parsed.reason}
            scores.append(parsed.score)
            judged, streak = judged + 1, 0
        except JudgeParseError:
            row["llm"], failed, streak = {"error": "bad_output"}, failed + 1, streak + 1
        except Exception as error:  # noqa: BLE001 - a judge problem never fails the run; only the reason is kept
            reason = _reason(error) if isinstance(error, LLMError) else "provider_error"
            log.warning("Judge failed (%s)", type(error).__name__)
            row["llm"], failed, streak = {"error": reason}, failed + 1, streak + 1
    return {"judged": judged, "failed": failed, "mean": round(sum(scores) / len(scores), 2) if scores else None}


async def run_evaluation(
    db: AsyncSession, scope: WorkspaceScope, dataset: EvaluationDataset, kb: KnowledgeBase, config: dict[str, Any],
    *, name: str | None, llm_eval: bool, provider_factory: Callable[[], LLMClient] | None = None,
) -> EvaluationRun:
    started = time.perf_counter()
    warnings: list[str] = []
    k = max(1, min(int(config["top_k"]), MAX_K))
    if k != config["top_k"]:
        warnings.append(f"top_k {config['top_k']} was reduced to {k} (evaluation allows 1 to {MAX_K}).")
    config = {**config, "top_k": k}
    rerank = rerank_mode(config)
    filters = make_filters(**config["filters"])
    questions = [q for q in (dataset.questions or []) if isinstance(q, dict)]
    labels = await resolve_labels(db, scope, kb.id, questions)
    model_error = False

    per_question: list[dict[str, Any]] = []
    evidence: dict[str, list[dict[str, Any]]] = {}
    retrieval_ms = rerank_ms = candidates = 0
    for index, (q, lab) in enumerate(zip(questions, labels, strict=True)):
        qid = str(q.get("id") or index)
        row: dict[str, Any] = {
            "id": qid, "question": q.get("question", ""), "expected_answer": q.get("expected_answer") or "",
            "label_level": lab.level, "status": "scored", "total_relevant": len(lab.relevant),
            "stale_labels": lab.stale, "reanchored_labels": lab.reanchored, "retrieved": [], "metrics": None,
            "latency_ms": 0}
        per_question.append(row)
        if lab.status != "ready":  # nothing to score: not retrieved, never counted as zero
            row["status"] = lab.status
            continue
        began = time.perf_counter()
        try:
            rows = await retrieve(db, scope, kb.id, row["question"], mode=config["retrieval_method"], top_k=k,
                                  filters=filters, rerank=rerank)
        except Exception as error:  # noqa: BLE001 - one bad question does not fail the run
            log.warning("Evaluation retrieval failed (%s)", type(error).__name__)
            reason = str(error) if isinstance(error, ModelLoadError) else type(error).__name__  # carries the install hint
            row.update(status="error", error=f"retrieval failed: {reason}", latency_ms=_ms(began))
            if isinstance(error, ModelLoadError) and not model_error:
                model_error = True
                warnings.append(f"The '{rerank}' reranker or the embedding model could not be loaded; "
                                "there is no fallback. " + str(error).split("\n", 1)[0])
            continue
        row["latency_ms"] = _ms(began)
        retrieval_ms += row["latency_ms"]
        rerank_ms += int(rows[0].rerank_ms or 0) if rows else 0
        candidates += len(rows)
        row["retrieved"] = _retrieved(rows, lab)
        row["metrics"] = compute_metrics([r["relevant"] for r in row["retrieved"]], len(lab.relevant), k)
        evidence[qid] = [{"chunk_id": str(r.chunk_id), "document_name": r.document_name, "text": r.text,
                          "page": r.page, "section": r.section} for r in rows]

    scored = [r for r in per_question if r["status"] == "scored"]
    counts = {s: sum(1 for r in per_question if r["status"] == s) for s in ("stale_labels", "unlabelled", "error")}
    level = _level(scored)
    if level == "mixed":
        warnings.append("Averages mix chunk-level and document-level questions; they are not directly comparable.")
    if counts["stale_labels"]:
        warnings.append(f"{counts['stale_labels']} question(s) have stale labels and were left out of the averages.")

    judge: dict[str, Any] = {"requested": llm_eval, "ran": False, "reason": None, "judged": 0, "failed": 0}
    provider = (provider_factory or LLMClient.from_settings)() if llm_eval else None
    if llm_eval and not provider.is_configured():
        judge["reason"] = "not_configured"
    elif llm_eval:
        outcome = await _judge(per_question, evidence, provider)
        judge.update(ran=True, judged=outcome["judged"], failed=outcome["failed"], mean=outcome["mean"])
    llm_score = judge.get("mean")

    averages = aggregate_metrics([r["metrics"] for r in scored]) if scored else {key: None for key in KEYS}
    metrics = {
        **averages, "questions": len(scored), "k": k, "label_level": level,
        "chunk_level_questions": sum(1 for r in scored if r["label_level"] == "chunk"),
        "document_level_questions": sum(1 for r in scored if r["label_level"] == "document"),
        "stale_labels": counts["stale_labels"], "unlabelled": counts["unlabelled"], "errors": counts["error"],
        "reanchored_labels": sum(r["reanchored_labels"] for r in per_question),
        "total_questions": len(per_question), "judge": judge, "warnings": warnings}
    if not scored:
        warnings.append("No question could be scored, so no averages are given (they are not zero).")

    total_ms = _ms(started)
    models = {"embedding": kb.embedding_model, "retrieval": config["retrieval_method"], "rerank": rerank,
              "judge": "llm" if judge["ran"] else "none", "chunk_source": "indexed" if kb.chunk_count else "empty"}
    nodes = [
        {"id": "labels", "label": "Resolve labels", "status": "ok", "duration_ms": 0,
         "detail": f"{counts['stale_labels']} stale, {counts['unlabelled']} unlabelled", "transition": "retrieve"},
        {"id": "retrieve", "label": "Retrieve and score", "status": "error" if counts["error"] and not scored else "ok",
         "duration_ms": retrieval_ms, "detail": f"{len(scored)} scored at {level} level", "transition": "judge"},
        {"id": "judge", "label": "LLM judge (optional)", "status": "ok" if judge["ran"] else "skipped",
         "duration_ms": 0, "detail": judge["reason"] or (f"{judge['judged']} judged, {judge['failed']} failed"
                                                         if judge["ran"] else "not requested"), "transition": None}]
    trace = await write_trace(
        db, scope, kind="evaluation", query=f"Evaluation run on dataset: {dataset.name}"[:500],
        knowledge_base_id=kb.id, timings={"total": total_ms, "retrieval": retrieval_ms, "rerank": rerank_ms},
        candidate_count=candidates, evidence_count=candidates, nodes=nodes, config=config, models=models,
        classification={"intent": "evaluation", "complexity": "batch", "route": "dataset"},
        outcome=f"{len(scored)} of {len(per_question)} questions scored ({level} level)")
    metrics["trace_id"] = str(trace.id)
    return await RunRepository(db, scope).add(
        dataset_id=dataset.id, knowledge_base_id=kb.id, name=name, config=config, metrics=metrics,
        per_question=per_question, llm_eval=judge["ran"],
        llm_score=Decimal(str(llm_score)) if llm_score is not None else None,
        status="complete" if scored else "failed", total_ms=total_ms, chunk_source=models["chunk_source"],
        chunk_count=kb.chunk_count, created_date=datetime.now(UTC))
