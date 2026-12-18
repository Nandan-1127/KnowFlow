"""Relevance labels for evaluation datasets.

text_hash rule: sha256 hex of the chunk text after collapsing every run of whitespace to one space and
trimming. Case and punctuation are kept. Chunks have no text_hash column; it is computed when needed.

Matching levels:
- a question with relevant_chunks is scored at CHUNK level (retrieved chunk id in the labelled set);
- otherwise a question with relevant_documents is scored at DOCUMENT level (retrieved document id in the set);
- a question with neither is "unlabelled" and is not scored.

A chunk label that no longer points at an existing chunk with the same text is re-anchored by
(document_id, chunk_index) + text_hash. If that fails the label is stale and the WHOLE question is reported as
"stale_labels" and left out of the averages. A document label whose document is gone is stale the same way.
Stale labels are never scored as zero. Only the labelled chunks and documents are loaded, never the whole KB."""

import hashlib
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, Document
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.repositories.scope import WorkspaceScope
from app.schemas.evaluation import QuestionIn

BATCH = 100


def text_hash(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()


def _batches(items: Sequence, size: int = BATCH) -> Iterable[Sequence]:
    for start in range(0, len(items), size):
        yield items[start:start + size]


async def _chunks_by_id(db: AsyncSession, scope: WorkspaceScope, kb_id: uuid.UUID, ids: Sequence[uuid.UUID]) -> dict:
    found: dict[uuid.UUID, Chunk] = {}
    for batch in _batches(list(ids)):
        for row in await ChunkRepository(db, scope).list(Chunk.id.in_(batch), Chunk.knowledge_base_id == kb_id):
            found[row.id] = row
    return found


async def _chunks_by_position(db: AsyncSession, scope: WorkspaceScope, kb_id: uuid.UUID,
                              positions: Sequence[tuple[uuid.UUID, int]]) -> dict:
    found: dict[tuple[uuid.UUID, int], Chunk] = {}
    for batch in _batches(list(positions)):
        match = or_(*[and_(Chunk.document_id == d, Chunk.chunk_index == i) for d, i in batch])
        for row in await ChunkRepository(db, scope).list(match, Chunk.knowledge_base_id == kb_id):
            found[(row.document_id, row.chunk_index)] = row
    return found


async def _document_ids(db: AsyncSession, scope: WorkspaceScope, kb_id: uuid.UUID,
                        ids: Sequence[uuid.UUID]) -> set[uuid.UUID]:
    found: set[uuid.UUID] = set()
    for batch in _batches(list(ids)):
        rows = await DocumentRepository(db, scope).list(Document.id.in_(batch), Document.knowledge_base_id == kb_id)
        found.update(r.id for r in rows)
    return found


def _invalid(problems: list[dict[str, Any]]) -> HTTPException:
    # Messages never contain ids: a label that points at another user's row reads exactly like one that does not exist.
    return HTTPException(422, problems)


def _problem(index: int, field: str, position: int | None, message: str) -> dict[str, Any]:
    loc: list[Any] = ["body", "questions", index, field]
    if position is not None:
        loc.append(position)
    return {"loc": loc, "msg": message, "type": "value_error"}


async def validate_questions(db: AsyncSession, scope: WorkspaceScope, kb_id: uuid.UUID,
                             questions: Sequence[QuestionIn]) -> list[dict[str, Any]]:
    """Checks that every label belongs to this knowledge base (and so this workspace); returns the JSONB form.

    Missing question ids are generated, missing text hashes are filled from the chunk's current text."""
    problems: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for i, q in enumerate(questions):
        if q.id is not None:
            if q.id in seen_ids:
                problems.append({"loc": ["body", "questions", i, "id"], "msg": "duplicate question id",
                                 "type": "value_error"})
            seen_ids.add(q.id)
    doc_ids = list({d for q in questions for d in q.relevant_documents})
    chunk_ids = list({c.chunk_id for q in questions for c in q.relevant_chunks})
    known_docs = await _document_ids(db, scope, kb_id, doc_ids) if doc_ids else set()
    known_chunks = await _chunks_by_id(db, scope, kb_id, chunk_ids) if chunk_ids else {}
    out: list[dict[str, Any]] = []
    for i, q in enumerate(questions):
        for j, doc_id in enumerate(q.relevant_documents):
            if doc_id not in known_docs:
                problems.append(_problem(i, "relevant_documents", j, "document not found in this knowledge base"))
        chunks: list[dict[str, Any]] = []
        for j, label in enumerate(q.relevant_chunks):
            chunk = known_chunks.get(label.chunk_id)
            if chunk is None:
                problems.append(_problem(i, "relevant_chunks", j, "chunk not found in this knowledge base"))
                continue
            if chunk.document_id != label.document_id or chunk.chunk_index != label.chunk_index:
                problems.append(_problem(i, "relevant_chunks", j, "document_id or chunk_index does not match the chunk"))
                continue
            current = text_hash(chunk.text)
            if label.text_hash is not None and label.text_hash != current:
                problems.append(_problem(i, "relevant_chunks", j, "text_hash does not match the chunk's current text"))
                continue
            chunks.append({"chunk_id": str(label.chunk_id), "document_id": str(label.document_id),
                           "chunk_index": label.chunk_index, "text_hash": current})
        item: dict[str, Any] = {
            "id": q.id or str(uuid.uuid4()), "question": q.question, "expected_answer": q.expected_answer,
            "relevant_documents": [str(d) for d in dict.fromkeys(q.relevant_documents)]}
        if chunks:
            item["relevant_chunks"] = chunks
        out.append(item)
    if problems:
        raise _invalid(problems)
    return out


@dataclass(frozen=True)
class QuestionLabels:
    level: str  # "chunk" | "document" | "none"
    status: str  # "ready" | "stale_labels" | "unlabelled"
    relevant: frozenset[uuid.UUID]  # chunk ids at chunk level, document ids at document level
    stale: int = 0  # labels that could not be anchored
    reanchored: int = 0  # chunk labels found again through (document_id, chunk_index) + text_hash


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


async def resolve_labels(db: AsyncSession, scope: WorkspaceScope, kb_id: uuid.UUID,
                         questions: Sequence[dict[str, Any]]) -> list[QuestionLabels]:
    """One result per stored question, in order. Loads only the labelled chunks and documents."""
    chunk_labels = [(c.get("chunk_id"), c) for q in questions for c in (q.get("relevant_chunks") or [])
                    if isinstance(c, dict)]
    by_id = await _chunks_by_id(db, scope, kb_id, [u for raw, _ in chunk_labels if (u := _uuid(raw))]) \
        if chunk_labels else {}

    def intact(label: dict[str, Any]) -> Chunk | None:
        chunk = by_id.get(_uuid(label.get("chunk_id")))
        if chunk is None:
            return None
        wanted = label.get("text_hash")
        return chunk if wanted is None or text_hash(chunk.text) == wanted else None

    lost = {(d, int(c["chunk_index"])) for _, c in chunk_labels if intact(c) is None
            and (d := _uuid(c.get("document_id"))) is not None and isinstance(c.get("chunk_index"), int)}
    by_position = await _chunks_by_position(db, scope, kb_id, sorted(lost, key=str)) if lost else {}

    doc_wanted = [u for q in questions if not q.get("relevant_chunks")
                  for raw in (q.get("relevant_documents") or []) if (u := _uuid(raw))]
    known_docs = await _document_ids(db, scope, kb_id, list(set(doc_wanted))) if doc_wanted else set()

    results: list[QuestionLabels] = []
    for q in questions:
        labels = [c for c in (q.get("relevant_chunks") or []) if isinstance(c, dict)]
        if labels:
            ids: set[uuid.UUID] = set()
            stale = reanchored = 0
            for label in labels:
                chunk = intact(label)
                if chunk is None:
                    document, index = _uuid(label.get("document_id")), label.get("chunk_index")
                    candidate = by_position.get((document, index)) if document and isinstance(index, int) else None
                    wanted = label.get("text_hash")
                    if candidate is not None and wanted is not None and text_hash(candidate.text) == wanted:
                        chunk, reanchored = candidate, reanchored + 1
                if chunk is None:
                    stale += 1
                else:
                    ids.add(chunk.id)
            results.append(QuestionLabels("chunk", "stale_labels" if stale else "ready", frozenset(ids), stale,
                                          reanchored))
            continue
        wanted_docs = [u for raw in (q.get("relevant_documents") or []) if (u := _uuid(raw)) is not None]
        malformed = len(q.get("relevant_documents") or []) - len(wanted_docs)
        if not wanted_docs and not malformed:
            results.append(QuestionLabels("none", "unlabelled", frozenset()))
            continue
        gone = sum(1 for d in set(wanted_docs) if d not in known_docs) + malformed
        results.append(QuestionLabels("document", "stale_labels" if gone else "ready",
                                      frozenset(d for d in wanted_docs if d in known_docs), gone))
    return results
