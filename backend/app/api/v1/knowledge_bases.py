import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1.scoping import not_found, scope_for, scope_for_workspace
from app.core.deps import get_current_user, get_db, session_factory
from app.models import Document, KnowledgeBase, User
from app.repositories.documents import DocumentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.scope import NotInWorkspace
from app.repositories.uploads import UploadRepository
from app.schemas.knowledge import EmbeddingJobCreate, KnowledgeBaseCreate, KnowledgeBaseOut, KnowledgeBaseUpdate, check_overlap
from app.services.knowledge import remove_files
from app.services.rag.kb_embedding import embed_knowledge_base
from app.services.storage import Storage, get_storage

router = APIRouter(tags=["knowledge-bases"])


@router.get("/workspaces/{workspace_id}/knowledge-bases", response_model=list[KnowledgeBaseOut])
async def list_knowledge_bases(
    workspace_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for_workspace(db, user, workspace_id)
    return await KnowledgeBaseRepository(db, scope).list_visible()


@router.post("/knowledge-bases", response_model=KnowledgeBaseOut, status_code=status.HTTP_201_CREATED)
async def create_knowledge_base(
    body: KnowledgeBaseCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for_workspace(db, user, body.workspace_id)
    row = await KnowledgeBaseRepository(db, scope).add(**body.model_dump(exclude={"workspace_id"}))
    await db.commit()
    return row


@router.get("/knowledge-bases/{kb_id}", response_model=KnowledgeBaseOut)
async def get_knowledge_base(kb_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    scope = await scope_for(db, user, KnowledgeBase, kb_id)
    return await KnowledgeBaseRepository(db, scope).require(kb_id)


@router.patch("/knowledge-bases/{kb_id}", response_model=KnowledgeBaseOut)
async def update_knowledge_base(
    kb_id: uuid.UUID, body: KnowledgeBaseUpdate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for(db, user, KnowledgeBase, kb_id)
    repo = KnowledgeBaseRepository(db, scope)
    current = await repo.require(kb_id)
    if current.is_shadow:
        raise HTTPException(409, "A variant copy cannot be edited; its settings are what identify it.")
    changes = body.model_dump(exclude_unset=True)
    try:  # the pair must be valid together, whichever of the two the caller sent
        check_overlap(changes.get("chunk_size", current.chunk_size), changes.get("chunk_overlap", current.chunk_overlap))
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    if not changes:
        return current
    row = await repo.update(kb_id, **changes)
    await db.commit()
    return row


@router.delete("/knowledge-bases/{kb_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_knowledge_base(
    kb_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: Storage = Depends(get_storage),
):
    """Documents and chunks go with it (database cascade), and so do its shadow KBs; their stored files and upload rows too."""
    scope = await scope_for(db, user, KnowledgeBase, kb_id)
    shadows = await KnowledgeBaseRepository(db, scope).list(KnowledgeBase.parent_kb_id == kb_id)  # go with it (FK cascade)
    documents = await DocumentRepository(db, scope).list(
        Document.knowledge_base_id.in_([kb_id, *(s.id for s in shadows)]))
    keys = [d.storage_key for d in documents if d.storage_key]  # shadow documents own a stored copy each
    try:
        await KnowledgeBaseRepository(db, scope).delete(kb_id)
    except NotInWorkspace:
        raise not_found("KnowledgeBase not found") from None
    await UploadRepository(db, user.id).delete_by_keys(keys)
    await db.commit()
    await run_in_threadpool(remove_files, storage, keys)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/knowledge-bases/{kb_id}/embeddings", response_model=KnowledgeBaseOut, status_code=status.HTTP_202_ACCEPTED)
async def start_embedding(
    kb_id: uuid.UUID,
    body: EmbeddingJobCreate,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    maker: async_sessionmaker[AsyncSession] = Depends(session_factory),
):
    """Embed every chunk of the KB under `model` in the background, keep the other models'
    vectors, then make `model` the active one. Poll GET /knowledge-bases/{id}: `embedding_target` is set while it runs,
    `embedding_error` says why a job failed. Chunks are not touched."""
    scope = await scope_for(db, user, KnowledgeBase, kb_id)
    repo = KnowledgeBaseRepository(db, scope)
    kb = await repo.require(kb_id)
    if kb.embedding_target:
        raise HTTPException(409, f"Already embedding with '{kb.embedding_target}'. Wait for it to finish.")
    if await DocumentRepository(db, scope).count(Document.knowledge_base_id == kb_id, Document.status.in_(("queued", "processing"))):
        raise HTTPException(409, "Some documents are still being processed. Try again when they are ready.")
    row = await repo.update(kb_id, embedding_target=body.model, embedding_error=None)
    await db.commit()
    background.add_task(embed_knowledge_base, maker, user.id, kb_id, body.model)
    return row
