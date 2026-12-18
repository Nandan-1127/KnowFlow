"""Re-embed a whole knowledge base under one model.

Background task. It only ADDS chunk_embeddings rows for chunks that have none for the model: chunks and the rows of
other models are never touched. When nothing is missing any more it makes the model the KB's active one. It is safe
to run again after a failure (finished pages are kept) and picks up chunks that arrived while it ran.
Never raises: the outcome is written to knowledge_bases.embedding_target / embedding_error."""

from __future__ import annotations

import logging
import uuid

from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import KnowledgeBase
from app.repositories.chunks import ChunkRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.locate import workspace_of
from app.repositories.scope import NotInWorkspace, open_scope
from app.services.rag import embeddings
from app.services.rag.embeddings import ModelLoadError

log = logging.getLogger("uvicorn.error")
PAGE = 256  # chunks read per database round; the registry batches the encoder calls (EMBED_BATCH_SIZE) inside
MAX_RACES = 5  # a chunk deleted between reading and saving (a reprocess) is retried this many times
UNEXPECTED_MESSAGE = "Embedding failed unexpectedly; see the server log. You can start it again."


async def _finish(maker: async_sessionmaker[AsyncSession], user_id: uuid.UUID, kb_id: uuid.UUID, **values) -> None:
    async with maker() as db:
        ws = await workspace_of(db, user_id, KnowledgeBase, kb_id)
        if ws is None:
            return
        scope = await open_scope(db, user_id, ws)
        await KnowledgeBaseRepository(db, scope).update(kb_id, embedding_target=None, **values)
        await db.commit()


async def embed_knowledge_base(maker: async_sessionmaker[AsyncSession], user_id: uuid.UUID, kb_id: uuid.UUID, model: str) -> None:
    try:
        async with maker() as db:
            ws = await workspace_of(db, user_id, KnowledgeBase, kb_id)
            if ws is None:
                return
            scope = await open_scope(db, user_id, ws)
            chunks = ChunkRepository(db, scope)
            races = 0
            while True:
                batch = await chunks.missing_embeddings(kb_id, model, PAGE)
                if not batch:
                    break
                result = await run_in_threadpool(embeddings.embed_documents, model, [text for _, text in batch])
                try:
                    await chunks.add_embeddings(model, [(cid, vec[: result.dims]) for (cid, _), vec in zip(batch, result.vectors, strict=True)])
                    await db.commit()  # every finished page is kept
                except NotInWorkspace:
                    await db.rollback()
                    races += 1
                    if races > MAX_RACES:
                        raise
            await KnowledgeBaseRepository(db, scope).update(kb_id, embedding_model=model, embedding_target=None, embedding_error=None)
            await db.commit()
    except NotInWorkspace:
        return  # the KB was deleted while the job ran
    except ModelLoadError as exc:
        await _finish_quietly(maker, user_id, kb_id, str(exc))
    except Exception:  # noqa: BLE001
        log.exception("Embedding knowledge base %s with %s failed", kb_id, model)
        await _finish_quietly(maker, user_id, kb_id, UNEXPECTED_MESSAGE)


async def _finish_quietly(maker, user_id: uuid.UUID, kb_id: uuid.UUID, message: str) -> None:
    try:
        await _finish(maker, user_id, kb_id, embedding_error=message)
    except Exception:  # noqa: BLE001
        log.exception("Could not record the embedding failure for knowledge base %s", kb_id)
