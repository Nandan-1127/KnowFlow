import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1.scoping import not_found, scope_for
from app.core.deps import get_current_user, get_db, session_factory
from app.models import Document, KnowledgeBase, User
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.uploads import UploadRepository
from app.schemas.chunk import ChunkPreview, ChunkPreviewRequest, PreviewChunk
from app.schemas.document import PASTE_DEFAULT_NAME, DocumentCreate, DocumentOut
from app.services.ingestion.chunking import chunk_stats
from app.services.ingestion.extract import ExtractionError
from app.services.ingestion.pipeline import ChunkConfig, build_chunks, process_document, read_source
from app.services.knowledge import refresh_counts, remove_files
from app.services.storage import Storage, get_storage

router = APIRouter(tags=["documents"])


@router.get("/knowledge-bases/{kb_id}/documents", response_model=list[DocumentOut])
async def list_documents(kb_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    scope = await scope_for(db, user, KnowledgeBase, kb_id)
    return await DocumentRepository(db, scope).list(Document.knowledge_base_id == kb_id)


@router.post("/knowledge-bases/{kb_id}/documents", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def create_document(
    kb_id: uuid.UUID,
    body: DocumentCreate,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: Storage = Depends(get_storage),
    maker: async_sessionmaker[AsyncSession] = Depends(session_factory),
):
    """Creates the row as 'queued' (returned as is) and schedules ingestion: extract, chunk, save chunks.
    'ready' later means chunked, not embedded."""
    scope = await scope_for(db, user, KnowledgeBase, kb_id)
    if body.file_id is not None:
        upload = await UploadRepository(db, user.id).get(body.file_id)
        if upload is None or not await run_in_threadpool(storage.exists, upload.storage_key):
            raise not_found("File not found")
        values = {
            "name": body.name or upload.original_name,
            "file_type": upload.original_name.rsplit(".", 1)[-1].lower(),  # validated at upload time
            "storage_key": upload.storage_key,
            "size_bytes": upload.size_bytes,
        }
    else:
        values = {
            "name": body.name or PASTE_DEFAULT_NAME,
            "file_type": "paste",
            "text": body.text,
            "size_bytes": len(body.text.encode("utf-8")),
        }
    try:
        row = await DocumentRepository(db, scope).add(knowledge_base_id=kb_id, status="queued", **values)
    except IntegrityError:  # the unique index on documents.storage_key
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This file is already attached to a document") from None
    await refresh_counts(db, scope, kb_id)
    await db.commit()
    background.add_task(process_document, maker, storage, user.id, row.id)
    return row


@router.post("/documents/{document_id}/reprocess", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def reprocess_document(
    document_id: uuid.UUID,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: Storage = Depends(get_storage),
    maker: async_sessionmaker[AsyncSession] = Depends(session_factory),
):
    """Deletes the old chunks and queues the document again with the KB's current chunking settings."""
    scope = await scope_for(db, user, Document, document_id)
    repo = DocumentRepository(db, scope)
    document = await repo.require(document_id)
    if document.status in ("queued", "processing"):
        raise HTTPException(status.HTTP_409_CONFLICT, "This document is already being processed")
    await ChunkRepository(db, scope).delete_for_document(document_id)
    row = await repo.update(document_id, status="queued", error="", chunk_count=0, processing_ms=None)
    await refresh_counts(db, scope, document.knowledge_base_id)
    await db.commit()
    background.add_task(process_document, maker, storage, user.id, document_id)
    return row


@router.post("/documents/{document_id}/chunk-preview", response_model=ChunkPreview)
async def chunk_preview(
    document_id: uuid.UUID,
    body: ChunkPreviewRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: Storage = Depends(get_storage),
):
    """Chunks the document with the given settings (KB settings for anything left out). Saves nothing."""
    scope = await scope_for(db, user, Document, document_id)
    document = await DocumentRepository(db, scope).require(document_id)
    kb = await KnowledgeBaseRepository(db, scope).require(document.knowledge_base_id)
    config = ChunkConfig(
        body.chunking_strategy or kb.chunking_strategy,
        body.chunk_size or kb.chunk_size,
        kb.chunk_overlap if body.chunk_overlap is None else body.chunk_overlap,
    )
    if config.chunk_overlap >= config.chunk_size:
        raise HTTPException(422, "chunk_overlap must be smaller than chunk_size")
    try:
        extraction = await run_in_threadpool(read_source, storage, document.file_type, document.storage_key, document.text)
        built = await run_in_threadpool(build_chunks, extraction, config)
    except ExtractionError as exc:
        raise HTTPException(422, str(exc)) from None
    return ChunkPreview(
        **config._asdict(),
        chunks=[PreviewChunk(**c) for c in built.chunks],
        total_before_cap=built.total_before_cap,
        dropped_by_cap=built.dropped,
        stats=chunk_stats(built.chunks),
        warning=built.warning,
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: Storage = Depends(get_storage),
):
    """Removes the row, its chunks (database cascade), the upload row and the stored file; recounts the KB."""
    scope = await scope_for(db, user, Document, document_id)
    repo = DocumentRepository(db, scope)
    document = await repo.require(document_id)
    kb_id, key = document.knowledge_base_id, document.storage_key
    await repo.delete(document_id)
    await refresh_counts(db, scope, kb_id)
    if key:
        await UploadRepository(db, user.id).delete_by_keys([key])
    await db.commit()  # file removal comes after the commit: worst case is an orphan file, never a dangling row
    if key:
        await run_in_threadpool(remove_files, storage, [key])
    return Response(status_code=status.HTTP_204_NO_CONTENT)
