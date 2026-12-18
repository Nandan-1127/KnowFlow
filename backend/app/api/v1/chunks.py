import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.scoping import not_found, scope_for
from app.core.deps import get_current_user, get_db
from app.models import KnowledgeBase, User
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.schemas.chunk import ChunkPage

router = APIRouter(tags=["chunks"])


@router.get("/knowledge-bases/{kb_id}/chunks", response_model=ChunkPage)
async def list_chunks(
    kb_id: uuid.UUID,
    document_id: uuid.UUID | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Chunks of one knowledge base, optionally of one document, in reading order. Paginated."""
    scope = await scope_for(db, user, KnowledgeBase, kb_id)
    if document_id is not None:
        document = await DocumentRepository(db, scope).get(document_id)
        if document is None or document.knowledge_base_id != kb_id:
            raise not_found("Document not found")
    items, total = await ChunkRepository(db, scope).page(kb_id, document_id, limit, offset)
    return ChunkPage(items=items, total=total, limit=limit, offset=offset)
