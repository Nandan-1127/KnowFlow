"""Dense (vector) search over stored embeddings. The query is embedded with the KB's active model through the
embedding registry (the BGE query prefix lives there). 'hashed-128' is a HEURISTIC (feature hashing);
the semantic models are real neural models and need the `ml` extra.
A chunk that has no vector for the model (never embedded under it) cannot be found by dense search."""

import uuid

from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.chunks import ChunkRepository, DenseHit
from app.repositories.scope import WorkspaceScope
from app.services.rag import embeddings
from app.services.rag.filters import ChunkFilters, filter_clauses


async def dense_search(
    session: AsyncSession,
    scope: WorkspaceScope,
    kb_id: uuid.UUID,
    model: str,
    query: str,
    top_k: int,
    filters: ChunkFilters | None = None,
) -> list[DenseHit]:
    """Embed `query` with `model` (in a worker thread: a real model is CPU-heavy) and return the top_k nearest chunks.
    Raises embeddings.ModelLoadError if a semantic model cannot be loaded."""
    query_vector = (await run_in_threadpool(embeddings.embed_query, model, query)).vector
    return await ChunkRepository(session, scope).dense_search(kb_id, model, query_vector, top_k, *filter_clauses(filters))
