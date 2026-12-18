"""Runs one chat question: the query graph over the real retriever, then the answer service."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, KnowledgeBase
from app.repositories.chunks import ChunkRepository
from app.repositories.scope import WorkspaceScope
from app.services.graph.build import compile_graph, run_graph
from app.services.graph.machine import Candidate, GraphResult, RetrievalResult
from app.services.llm.service import GenerationResult, generate_answer
from app.services.rag.filters import filter_clauses, make_filters
from app.services.rag.retrieval import RetrievedChunk, retrieve

SNIPPET_CHARS = 240
STORED_EVIDENCE = 8


@dataclass
class Answered:
    result: GraphResult
    llm: GenerationResult | None
    evidence: list[dict[str, Any]]  # what the message stores: a snippet, never the full chunk
    chunk_count: int


def _snippet(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= SNIPPET_CHARS else flat[: SNIPPET_CHARS - 1] + "…"


def _shape(candidate: Candidate, rank: int, row: RetrievedChunk) -> dict[str, Any]:
    original = candidate.original_rank or rank
    return {
        "rank": rank, "original_rank": original, "rerank_rank": candidate.new_rank, "reranker": candidate.reranker,
        "rank_delta": original - candidate.new_rank if candidate.new_rank else 0,
        "score": candidate.score, "rerank_score": candidate.rerank_score,
        "dense_score": row.dense_score, "bm25_score": row.bm25_score,
        "chunk_id": candidate.chunk_id, "document_id": str(row.document_id), "document_name": row.document_name,
        "page": row.page, "section": row.section, "chunk_index": row.chunk_index, "snippet": _snippet(row.text),
    }


async def answer_question(
    session: AsyncSession, scope: WorkspaceScope, kb: KnowledgeBase, question: str,
    history: Sequence[Mapping[str, Any]], config: dict[str, Any], conversation_id: uuid.UUID,
) -> Answered:
    kb_id = kb.id
    chunks = ChunkRepository(session, scope)
    rows: dict[str, RetrievedChunk] = {}
    llm: list[GenerationResult] = []

    async def retriever(query: str, current: dict[str, Any]) -> RetrievalResult:
        filters = make_filters(**(current.get("filters") or {}))
        depth = max(current["top_k"], current["rerank_top_k"])  # legacy retrieve()
        found = await retrieve(session, scope, kb_id, query, current["retrieval_method"], depth, filters)
        for row in found:
            rows[str(row.chunk_id)] = row
        pool = await chunks.count(Chunk.knowledge_base_id == kb_id, *filter_clauses(filters))
        return RetrievalResult([Candidate(str(r.chunk_id), r.text, r.score) for r in found], pool)

    async def generate(request: dict[str, Any]) -> Mapping[str, Any]:
        items = [{**item, "document_name": rows[item["chunk_id"]].document_name,
                  "page": rows[item["chunk_id"]].page, "section": rows[item["chunk_id"]].section}
                 for item in request["evidence"]]
        llm.append(await generate_answer(request["query"], items))
        return llm[-1].as_graph_output()

    # a fresh in-memory checkpointer per request: history comes from the database, so nothing is kept in RAM
    result = await run_graph(compile_graph(), question, retriever=retriever, conversation_id=str(conversation_id),
                             history=history, config=config, generate_answer=generate)
    cited = set(result.citations)
    evidence = [_shape(c, rank, rows[c.chunk_id]) for rank, c in enumerate(result.evidence, 1)
                if rank <= STORED_EVIDENCE or rank in cited]
    total = await chunks.count(Chunk.knowledge_base_id == kb_id)
    return Answered(result, llm[-1] if llm else None, evidence, total)
