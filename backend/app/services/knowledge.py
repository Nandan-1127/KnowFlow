import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, Document
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.scope import WorkspaceScope
from app.services.storage import Storage

log = logging.getLogger("uvicorn.error")


async def refresh_counts(db: AsyncSession, scope: WorkspaceScope, kb_id: uuid.UUID) -> None:
    """Recount from the tables instead of incrementing, so the numbers cannot drift."""
    documents = await DocumentRepository(db, scope).count(Document.knowledge_base_id == kb_id)
    chunks = await ChunkRepository(db, scope).count(Chunk.knowledge_base_id == kb_id)
    await KnowledgeBaseRepository(db, scope).update(kb_id, document_count=documents, chunk_count=chunks)


def remove_files(storage: Storage, keys: list[str]) -> None:
    """Runs AFTER the database commit. A failure leaves an orphan file (logged), never a row without a file."""
    for key in keys:
        try:
            storage.delete(key)
        except Exception:  # noqa: BLE001 - one bad file must not hide the others
            log.exception("Could not delete stored file %s", key)
