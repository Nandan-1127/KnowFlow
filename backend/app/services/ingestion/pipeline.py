"""Ingestion pipeline: read the source, extract text, chunk, save chunks, update document and KB.

"ready" means chunked AND embedded with the KB's model through the embedding registry. If the
model cannot be loaded (e.g. the `ml` extra is missing) the document is marked failed with the install hint.
The background entry point opens its own database session; it never reuses the request's.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime
from typing import NamedTuple

from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Document
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.locate import workspace_of
from app.repositories.scope import NotInWorkspace, open_scope
from app.services.ingestion.chunking import MAX_CHUNKS_PER_DOCUMENT, Chunk, apply_chunk_cap, chunk_document
from app.services.ingestion.extract import Extraction, ExtractionError, extract_text
from app.services.knowledge import refresh_counts
from app.services.rag import embeddings
from app.services.rag.bm25 import term_stats
from app.services.rag.embeddings import ModelLoadError
from app.services.rag.text import tokenize
from app.services.storage import Storage, StorageError

log = logging.getLogger("uvicorn.error")

MIN_TEXT_CHARS = 20  # legacy: shorter text means nothing readable
NO_TEXT_MESSAGE = "No readable text found in this file."
UNEXPECTED_MESSAGE = "Something went wrong while processing this document. Try reprocess; see the server log."


class ChunkConfig(NamedTuple):
    chunking_strategy: str
    chunk_size: int
    chunk_overlap: int


class Built(NamedTuple):
    chunks: list[Chunk]
    total_before_cap: int
    dropped: int
    warning: str


def read_source(storage: Storage | None, file_type: str, storage_key: str | None, text: str | None) -> Extraction:
    """Blocking (file read + parsing): call through run_in_threadpool."""
    if storage_key:
        try:
            with storage.open(storage_key) as handle:
                data = handle.read()
        except StorageError as exc:
            raise ExtractionError("The stored file could not be found.") from exc
        return extract_text(data, file_type)
    return extract_text((text or "").encode("utf-8"), "txt")  # pasted text


def index_terms(texts: list[str]) -> list[tuple[dict[str, int], int]]:
    """Pure CPU work: BM25 term counts and token total per chunk, with the same tokenizer as the legacy JS."""
    return [term_stats(tokenize(t)) for t in texts]


def embed_all(texts: list[str], model: str) -> list[list[float]]:
    """CPU work (batches of EMBED_BATCH_SIZE inside the registry): vectors at their real size; padding to 384 happens at insert."""
    result = embeddings.embed_documents(model, texts)
    return [v[: result.dims] for v in result.vectors]


def build_chunks(extraction: Extraction, config: ChunkConfig) -> Built:
    """Pure CPU work. Applies the 300-chunk cap and says so, visibly, when it cuts."""
    text = extraction.text.replace("\r\n", "\n").strip()
    if len(text) < MIN_TEXT_CHARS:
        raise ExtractionError(NO_TEXT_MESSAGE)
    pieces = chunk_document(extraction.text, config._asdict())  # unstripped: form feeds carry the page numbers
    if not pieces:
        raise ExtractionError("Chunking produced no passages for this document.")
    capped = apply_chunk_cap(pieces)
    notes = []
    if capped.dropped:
        notes.append(
            f"Warning: only the first {MAX_CHUNKS_PER_DOCUMENT} of {capped.total} chunks were kept "
            f"({capped.dropped} dropped by the per-document limit)."
        )
    empty_pages = [p.number for p in extraction.pages if p.char_count == 0] if extraction.pages_are_real else []
    if empty_pages:
        notes.append(f"Warning: {len(empty_pages)} of {extraction.page_count} PDF pages had no text and were skipped (scanned pages? OCR is not supported).")
    return Built(capped.chunks, capped.total, capped.dropped, " ".join(notes))


async def _fail(maker: async_sessionmaker[AsyncSession], user_id: uuid.UUID, document_id: uuid.UUID, message: str, ms: int) -> None:
    async with maker() as db:
        ws = await workspace_of(db, user_id, Document, document_id)
        if ws is None:
            return
        scope = await open_scope(db, user_id, ws)
        docs = DocumentRepository(db, scope)
        doc = await docs.get(document_id)
        if doc is None:
            return
        await ChunkRepository(db, scope).delete_for_document(document_id)
        await docs.update(document_id, status="failed", error=message, chunk_count=0, processing_ms=ms)
        await refresh_counts(db, scope, doc.knowledge_base_id)
        ready = await docs.count(Document.knowledge_base_id == doc.knowledge_base_id, Document.status == "ready")
        await KnowledgeBaseRepository(db, scope).update(doc.knowledge_base_id, status="ready" if ready else "empty")  # legacy rule
        await db.commit()


async def process_document(maker: async_sessionmaker[AsyncSession], storage: Storage, user_id: uuid.UUID, document_id: uuid.UUID) -> None:
    """Background task. queued -> processing -> ready | failed. Never raises (a task has nobody to tell)."""
    started = time.perf_counter()

    def elapsed() -> int:
        return int((time.perf_counter() - started) * 1000)

    try:
        async with maker() as db:  # a fresh session, not the request's
            ws = await workspace_of(db, user_id, Document, document_id)
            if ws is None:
                return
            scope = await open_scope(db, user_id, ws)
            docs = DocumentRepository(db, scope)
            doc = await docs.get(document_id)
            if doc is None:
                return
            kb = await KnowledgeBaseRepository(db, scope).require(doc.knowledge_base_id)
            config = ChunkConfig(kb.chunking_strategy, kb.chunk_size, kb.chunk_overlap)
            args = (storage, doc.file_type, doc.storage_key, doc.text)
            name, kb_id = doc.name, kb.id
            await docs.update(document_id, status="processing", error="")
            await db.commit()

            try:
                extraction = await run_in_threadpool(read_source, *args)
                built = await run_in_threadpool(build_chunks, extraction, config)
                terms = await run_in_threadpool(index_terms, [c["text"] for c in built.chunks])
                embed_model = kb.embedding_model
                vectors = await run_in_threadpool(embed_all, [c["text"] for c in built.chunks], embed_model)
            except (ExtractionError, ModelLoadError) as exc:  # both carry a message meant for the user
                message = str(exc)
            except Exception:  # noqa: BLE001 - recorded on the document, details in the log
                log.exception("Processing document %s failed", document_id)
                message = UNEXPECTED_MESSAGE
            else:
                chunks_repo = ChunkRepository(db, scope)
                await chunks_repo.delete_for_document(document_id)
                created = await chunks_repo.add_many(
                    [
                        {
                            "knowledge_base_id": kb_id,
                            "document_id": document_id,
                            "document_name": name,
                            "text": c["text"],
                            "page": c["page"],
                            "section": c["section"],
                            "chunk_index": c["chunk_index"],
                            "char_count": c["char_count"],
                            "token_count": c["token_count"],
                            "chunking_strategy": config.chunking_strategy,
                            "embedding_model": embed_model,
                            "term_freqs": tf,
                            "term_count": tc,
                        }
                        for c, (tf, tc) in zip(built.chunks, terms, strict=True)
                    ]
                )
                await chunks_repo.add_embeddings(embed_model, [(row.id, vec) for row, vec in zip(created, vectors, strict=True)])
                warning = built.warning
                sections = list(dict.fromkeys(c["section"] for c in built.chunks if c["section"]))
                await docs.update(
                    document_id,
                    status="ready",
                    error=warning,
                    embedding_model=embed_model,
                    chunk_count=len(built.chunks),
                    char_count=len(extraction.text),
                    page_count=extraction.page_count,
                    sections=sections,
                    chunking_strategy=config.chunking_strategy,
                    processing_ms=elapsed(),
                )
                await refresh_counts(db, scope, kb_id)
                await KnowledgeBaseRepository(db, scope).update(kb_id, status="ready", last_indexed_at=datetime.now(UTC))
                await db.commit()
                return
        await _fail(maker, user_id, document_id, message, elapsed())
    except NotInWorkspace:
        return  # the document or its KB was deleted while queued
    except Exception:  # noqa: BLE001
        log.exception("Could not save the result for document %s", document_id)
        try:
            await _fail(maker, user_id, document_id, UNEXPECTED_MESSAGE, elapsed())
        except Exception:  # noqa: BLE001
            log.exception("Could not mark document %s as failed", document_id)
