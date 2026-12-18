"""Shadow knowledge bases for chunking/embedding variants.

A variant = a hidden KB (`is_shadow`, `parent_kb_id`) holding COPIES of the parent's ready documents, built by the
normal ingestion pipeline with the variant's chunking strategy, size, overlap and embedding model. The parent is never
touched. Each shadow document gets its OWN stored copy of the file (no upload row), so the unique index on
documents.storage_key still holds. Chunking per document is capped at 300 chunks by the pipeline.

ensure_variant_kb() returns at once; the build runs in the background, one document at a time (low RAM). Poll with
variant_status() or wait_for_variant(). Shadows are heuristic nothing: they are real chunks and real embeddings of the
chosen model (hashed-128 stays heuristic feature hashing). Chunk labels from a dataset do NOT carry over (new chunk and
document ids)."""

import asyncio
import hashlib
import logging
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import BackgroundTasks
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import Text, cast, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Document, Experiment, KnowledgeBase
from app.repositories.documents import DocumentRepository
from app.repositories.experiments import ExperimentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.scope import WorkspaceScope, open_scope
from app.schemas.knowledge import CHUNK_OVERLAP_MAX, CHUNK_OVERLAP_MIN, CHUNK_SIZE_MAX, CHUNK_SIZE_MIN, check_overlap
from app.services.ingestion.pipeline import process_document
from app.services.knowledge import refresh_counts, remove_files
from app.services.storage import Storage, StorageError

log = logging.getLogger("uvicorn.error")

STRATEGIES = ("fixed", "recursive", "structure")
EMBEDDING_MODELS = ("semantic-bge", "semantic-minilm", "hashed-128")
MAX_SHADOW_DOCUMENTS = 20  # a guard for 8 GB RAM, CPU only; more documents -> ShadowError, nothing is truncated
UNUSED_GRACE = timedelta(hours=1)  # cleanup leaves younger shadows alone (a build or an experiment may be starting)
BUILD_TIMEOUT = timedelta(minutes=30)  # a shadow still "building" after this is treated as dead, not reused

_tasks: set[asyncio.Task] = set()  # keeps background builds alive when no BackgroundTasks is given


class ShadowError(ValueError):
    """The variant cannot be built (bad settings, no ready documents, too many documents, a missing source file)."""


@dataclass(frozen=True)
class VariantKB:
    kb: KnowledgeBase
    created: bool  # False: an existing shadow was reused, or the variant equals the parent and the parent is returned


def _validate(strategy: str, size: int, overlap: int, model: str) -> None:
    if strategy not in STRATEGIES:
        raise ShadowError(f"chunking_strategy must be one of: {', '.join(STRATEGIES)}")
    if model not in EMBEDDING_MODELS:
        raise ShadowError(f"embedding_model must be one of: {', '.join(EMBEDDING_MODELS)}")
    if not CHUNK_SIZE_MIN <= size <= CHUNK_SIZE_MAX:
        raise ShadowError(f"chunk_size must be {CHUNK_SIZE_MIN} to {CHUNK_SIZE_MAX}")
    if not CHUNK_OVERLAP_MIN <= overlap <= CHUNK_OVERLAP_MAX:
        raise ShadowError(f"chunk_overlap must be {CHUNK_OVERLAP_MIN} to {CHUNK_OVERLAP_MAX}")
    try:
        check_overlap(size, overlap)
    except ValueError as error:
        raise ShadowError(str(error)) from None


def _fingerprint(docs) -> Counter:
    """What a copy must share with its source: no source-id column exists, so name + type + size stand in for it."""
    return Counter((d.name, d.file_type, d.size_bytes or 0) for d in docs)


async def _documents(db: AsyncSession, scope: WorkspaceScope, kb_id: uuid.UUID, *where) -> list[Document]:
    return await DocumentRepository(db, scope).list(Document.knowledge_base_id == kb_id, *where,
                                                    order_by=Document.created_date.asc(),
                                                    limit=MAX_SHADOW_DOCUMENTS + 1)


async def variant_status(db: AsyncSession, scope: WorkspaceScope, kb_id: uuid.UUID) -> dict:
    """{status: building|ready|failed, documents, ready, failed, chunk_count, error}. Safe to poll."""
    kb = await KnowledgeBaseRepository(db, scope).require(kb_id)
    docs = await _documents(db, scope, kb_id)
    ready = sum(d.status == "ready" for d in docs)
    failed = [d for d in docs if d.status == "failed"]
    building = any(d.status in ("queued", "processing") for d in docs)
    state = "building" if building else ("failed" if failed or not docs else "ready")
    return {"status": state, "documents": len(docs), "ready": ready, "failed": len(failed),
            "chunk_count": kb.chunk_count, "error": next((d.error for d in failed if d.error), None)}


async def wait_for_variant(maker: async_sessionmaker[AsyncSession], user_id: uuid.UUID, workspace_id: uuid.UUID,
                           kb_id: uuid.UUID, *, timeout_s: float = 600, interval_s: float = 0.5) -> dict:
    """Polls variant_status() with a fresh session each time until it is no longer building (or the time is up)."""
    deadline = asyncio.get_running_loop().time() + timeout_s
    while True:
        async with maker() as db:
            state = await variant_status(db, await open_scope(db, user_id, workspace_id), kb_id)
        if state["status"] != "building" or asyncio.get_running_loop().time() >= deadline:
            return state
        await asyncio.sleep(interval_s)


async def _build(maker, storage: Storage, user_id: uuid.UUID, document_ids: list[uuid.UUID]) -> None:
    for document_id in document_ids:  # one at a time: one embedding job in memory
        await process_document(maker, storage, user_id, document_id)  # never raises


async def _copy_file(storage: Storage, key: str) -> str:
    def copy() -> str:
        with storage.open(key) as handle:
            return storage.save(handle.read())
    try:
        return await run_in_threadpool(copy)
    except StorageError:
        raise ShadowError("A source file of the knowledge base is missing, so it cannot be copied.") from None


async def _reusable(db: AsyncSession, scope: WorkspaceScope, shadow: KnowledgeBase, source_prints: Counter) -> bool:
    docs = await _documents(db, scope, shadow.id)
    if not docs or any(d.status == "failed" for d in docs):
        return False
    if any(d.status in ("queued", "processing") for d in docs) and \
            datetime.now(UTC) - shadow.created_date > BUILD_TIMEOUT:
        return False  # its background task is gone (restart)
    return _fingerprint(docs) == source_prints  # the parent gained, lost or swapped a document: build a new one


async def ensure_variant_kb(
    db: AsyncSession, scope: WorkspaceScope, user_id: uuid.UUID, maker: async_sessionmaker[AsyncSession],
    storage: Storage, parent_kb_id: uuid.UUID, chunking_strategy: str, chunk_size: int, chunk_overlap: int,
    embedding_model: str, *, background: BackgroundTasks | None = None,
) -> VariantKB:
    """The parent itself if the variant equals its settings; else a matching shadow (reused) or a new one.

    Raises NotInWorkspace for a KB that is not the caller's (the route turns it into 404) and ShadowError for a
    variant that cannot be built. A new shadow is returned while its documents are still queued."""
    _validate(chunking_strategy, chunk_size, chunk_overlap, embedding_model)
    kbs = KnowledgeBaseRepository(db, scope)
    parent = await kbs.require(parent_kb_id)
    if parent.is_shadow:
        raise ShadowError("A variant cannot be made from another variant.")
    same = (chunking_strategy, chunk_size, chunk_overlap, embedding_model)
    if same == (parent.chunking_strategy, parent.chunk_size, parent.chunk_overlap, parent.embedding_model):
        return VariantKB(parent, False)

    sources = await _documents(db, scope, parent.id, Document.status == "ready")
    if not sources:
        raise ShadowError("The knowledge base has no ready documents to copy.")
    if len(sources) > MAX_SHADOW_DOCUMENTS:
        raise ShadowError(f"A variant copies at most {MAX_SHADOW_DOCUMENTS} documents; this knowledge base has more.")
    prints = _fingerprint(sources)

    # two requests for the same variant must not build it twice: serialise on the variant key until commit
    digest = hashlib.sha256(f"{parent.id}:{same}".encode()).hexdigest()[:15]
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": int(digest, 16)})
    candidates = await kbs.list(KnowledgeBase.parent_kb_id == parent.id, KnowledgeBase.is_shadow.is_(True),
                                KnowledgeBase.chunking_strategy == chunking_strategy,
                                KnowledgeBase.chunk_size == chunk_size, KnowledgeBase.chunk_overlap == chunk_overlap,
                                KnowledgeBase.embedding_model == embedding_model)
    for shadow in candidates:  # newest first
        if await _reusable(db, scope, shadow, prints):
            return VariantKB(shadow, False)

    copied: list[str] = []
    try:
        shadow = await kbs.add(
            name=f"Variant of {parent.name}"[:120], description=f"{chunking_strategy}, size {chunk_size}, overlap "
            f"{chunk_overlap}, {embedding_model}", chunking_strategy=chunking_strategy, chunk_size=chunk_size,
            chunk_overlap=chunk_overlap, embedding_model=embedding_model, is_shadow=True, parent_kb_id=parent.id,
            created_date=datetime.now(UTC), updated_date=datetime.now(UTC))
        document_ids: list[uuid.UUID] = []
        for source in sources:
            key = None
            if source.storage_key:
                key = await _copy_file(storage, source.storage_key)
                copied.append(key)
            row = await DocumentRepository(db, scope).add(
                knowledge_base_id=shadow.id, name=source.name, file_type=source.file_type, storage_key=key,
                text=source.text, size_bytes=source.size_bytes, status="queued", error="")
            document_ids.append(row.id)
        await refresh_counts(db, scope, shadow.id)
        await db.commit()
    except BaseException:
        await db.rollback()
        await run_in_threadpool(remove_files, storage, copied)  # no row points at these copies
        raise
    if background is not None:
        background.add_task(_build, maker, storage, user_id, document_ids)
    else:
        task = asyncio.create_task(_build(maker, storage, user_id, document_ids))
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
    return VariantKB(shadow, True)


async def cleanup_unused_shadows(
    db: AsyncSession, scope: WorkspaceScope, storage: Storage, *, older_than: timedelta = UNUSED_GRACE,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> list[uuid.UUID]:
    """Deletes shadow KBs of this workspace that are older than `older_than` and not used by any experiment.

    "Used" = an experiment that points at the shadow through knowledge_base_id, or whose configs or results mention
    its id (the experiments prompt must write the shadow id there). Returns the removed ids; stored copies go too."""
    kbs, experiments = KnowledgeBaseRepository(db, scope), ExperimentRepository(db, scope)
    shadows = await kbs.list(KnowledgeBase.is_shadow.is_(True), KnowledgeBase.created_date < now() - older_than)
    removed: list[uuid.UUID] = []
    keys: list[str] = []
    for shadow in shadows:
        sid = str(shadow.id)
        used = await experiments.count(
            (Experiment.knowledge_base_id == shadow.id) | (cast(Experiment.results, Text).contains(sid))
            | (cast(Experiment.configs, Text).contains(sid)))
        if used:
            continue
        keys += [d.storage_key for d in await _documents(db, scope, shadow.id) if d.storage_key]
        await kbs.delete(shadow.id)  # documents and chunks cascade
        removed.append(shadow.id)
    if removed:
        await db.commit()
        await run_in_threadpool(remove_files, storage, keys)
    return removed
