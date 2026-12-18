import math
import uuid
from collections.abc import Sequence
from typing import Any, NamedTuple

from sqlalchemy import delete, func, or_, select, update

from app.models import Chunk, ChunkEmbedding
from app.repositories.base import ScopedRepository, writing
from app.repositories.scope import MARK, OPTION, NotInWorkspace

VECTOR_DIMS = 384


def pad_vector(vector: list[float]) -> list[float]:
    """Zero-pad to 384. Dot product and norms are unchanged, so cosine is unaffected."""
    if not 0 < len(vector) <= VECTOR_DIMS:
        raise ValueError(f"vector must have 1..{VECTOR_DIMS} dims, got {len(vector)}")
    return [float(x) for x in vector] + [0.0] * (VECTOR_DIMS - len(vector))


class DenseHit(NamedTuple):
    chunk_id: uuid.UUID
    similarity: float  # 1 - cosine distance; 0.0 for a zero vector (legacy cosine() returns 0 there)


class PoolStats(NamedTuple):
    """BM25 corpus statistics of one (filtered) pool of chunks, from a single SQL aggregate."""

    total: int  # chunks in the pool
    total_length: int  # sum of term_count
    missing: int  # chunks whose term statistics are not computed yet (must be 0 to score)
    df: dict[str, int]  # document frequency, only for the requested terms


class Candidate(NamedTuple):
    chunk_id: uuid.UUID
    term_count: int
    tf: dict[str, int]  # counts for the requested query terms only (never the text, never all terms)


class ChunkRepository(ScopedRepository[Chunk]):
    model = Chunk

    async def add_many(self, rows: list[dict]) -> list[Chunk]:
        """Bulk insert for one document's chunks. Each dict needs knowledge_base_id and document_id."""
        for kb_id, doc_id in {(r["knowledge_base_id"], r["document_id"]) for r in rows}:
            await self._check_references({"knowledge_base_id": kb_id, "document_id": doc_id})
        async with writing(self._session):
            created = [Chunk(workspace_id=self._scope.workspace_id, **r) for r in rows]
            self._session.add_all(created)
        return created  # ids are filled in by the flush that ends the `writing` block

    async def delete_for_document(self, document_id: uuid.UUID) -> None:
        stmt = delete(Chunk).where(self._in_scope(Chunk), Chunk.document_id == document_id)
        await self._session.execute(stmt.execution_options(**{OPTION: MARK}))

    async def page(self, kb_id: uuid.UUID, document_id: uuid.UUID | None, limit: int, offset: int) -> tuple[list[Chunk], int]:
        """One page of a KB's chunks (optionally one document's), in reading order, plus the total."""
        where = [Chunk.knowledge_base_id == kb_id]
        if document_id is not None:
            where.append(Chunk.document_id == document_id)
        total = await self.count(*where)
        stmt = self._select().where(*where).order_by(Chunk.document_id, Chunk.chunk_index).limit(limit).offset(offset)
        return list(await self._session.scalars(stmt)), total

    async def add_embedding(self, chunk_id: uuid.UUID, model: str, vector: list[float]) -> ChunkEmbedding:
        padded = pad_vector(vector)
        await self.require(chunk_id)
        row = ChunkEmbedding(chunk_id=chunk_id, model=model, dims=len(vector), embedding=padded)
        async with writing(self._session):
            self._session.add(row)
        return row

    async def get_embedding(self, chunk_id: uuid.UUID, model: str) -> ChunkEmbedding:
        stmt = (
            select(ChunkEmbedding)
            .join(Chunk, Chunk.id == ChunkEmbedding.chunk_id)
            .where(self._in_scope(Chunk), ChunkEmbedding.chunk_id == chunk_id, ChunkEmbedding.model == model)
        )
        row = await self._session.scalar(stmt.execution_options(**{OPTION: MARK}))
        if row is None:
            raise NotInWorkspace("embedding not found")
        return row

    async def add_embeddings(self, model: str, pairs: Sequence[tuple[uuid.UUID, list[float]]]) -> None:
        """Batch insert one vector per chunk for one model. Vectors are zero-padded to 384; `dims` keeps the real size."""
        if not pairs:
            return
        ids = [chunk_id for chunk_id, _ in pairs]
        if await self.count(Chunk.id.in_(ids)) != len(set(ids)):
            raise NotInWorkspace("chunk not found")
        rows = [ChunkEmbedding(chunk_id=i, model=model, dims=len(v), embedding=pad_vector(v)) for i, v in pairs]
        async with writing(self._session):
            self._session.add_all(rows)

    async def dense_search(
        self, kb_id: uuid.UUID, model: str, query_vector: list[float], limit: int, *filters: Any
    ) -> list[DenseHit]:
        """Nearest chunks of one KB for one embedding model by pgvector cosine distance (`<=>`), best first.
        `filters` are clauses on Chunk columns only (see services/rag/filters.py). The query vector is padded like stored ones."""
        if limit < 1:
            raise ValueError("limit must be at least 1")
        self._check_clauses(*filters)
        distance = ChunkEmbedding.embedding.cosine_distance(pad_vector(query_vector))
        stmt = (
            self._select(Chunk.id, distance.label("distance"))
            .select_from(Chunk)
            .join(ChunkEmbedding, ChunkEmbedding.chunk_id == Chunk.id)
            .where(Chunk.knowledge_base_id == kb_id, ChunkEmbedding.model == model, *filters)
            .order_by(distance, Chunk.chunk_index, Chunk.id)
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).all()
        return [DenseHit(r.id, 0.0 if r.distance is None or math.isnan(r.distance) else 1.0 - float(r.distance)) for r in rows]

    def bm25_stats_stmt(self, kb_id: uuid.UUID, terms: Sequence[str], *filters: Any):
        """N, total length, count of chunks without statistics, and df for each term: one aggregate, no rows fetched."""
        self._check_clauses(*filters)
        columns = [
            func.count(),
            func.coalesce(func.sum(Chunk.term_count), 0),
            func.count().filter(Chunk.term_count.is_(None)),
            *(func.count().filter(Chunk.term_freqs.has_key(t)) for t in terms),
        ]
        return self._select(*columns).where(Chunk.knowledge_base_id == kb_id, *filters)

    def bm25_candidates_stmt(self, kb_id: uuid.UUID, terms: Sequence[str], *filters: Any):
        """Only chunks containing at least one query term; selects id, length and those terms' counts, not the text."""
        self._check_clauses(*filters)
        counts = [Chunk.term_freqs[t].astext for t in terms]
        return (
            self._select(Chunk.id, Chunk.term_count, *counts)
            .where(Chunk.knowledge_base_id == kb_id, or_(*(Chunk.term_freqs.has_key(t) for t in terms)), *filters)
            .order_by(Chunk.document_id, Chunk.chunk_index)
        )

    async def bm25_stats(self, kb_id: uuid.UUID, terms: Sequence[str], *filters: Any) -> PoolStats:
        row = (await self._session.execute(self.bm25_stats_stmt(kb_id, terms, *filters))).one()
        return PoolStats(int(row[0]), int(row[1]), int(row[2]), {t: int(row[3 + i]) for i, t in enumerate(terms)})

    async def bm25_candidates(self, kb_id: uuid.UUID, terms: Sequence[str], *filters: Any) -> list[Candidate]:
        rows = (await self._session.execute(self.bm25_candidates_stmt(kb_id, terms, *filters))).all()
        return [
            Candidate(r[0], int(r[1]), {t: int(v) for t, v in zip(terms, r[2:], strict=True) if v is not None})
            for r in rows
        ]

    async def missing_embeddings(self, kb_id: uuid.UUID, model: str, limit: int) -> list[tuple[uuid.UUID, str]]:
        """Chunks of one KB that have no vector for `model` yet (oldest document first), for the re-embedding job."""
        has_row = select(ChunkEmbedding.chunk_id).where(ChunkEmbedding.chunk_id == Chunk.id, ChunkEmbedding.model == model).exists()
        stmt = (
            self._select(Chunk.id, Chunk.text)
            .where(Chunk.knowledge_base_id == kb_id, ~has_row)
            .order_by(Chunk.document_id, Chunk.chunk_index, Chunk.id)
            .limit(limit)
        )
        return [(r[0], r[1]) for r in (await self._session.execute(stmt)).all()]

    async def missing_term_stats(self, limit: int) -> list[tuple[uuid.UUID, str]]:
        """Chunks of this workspace still without BM25 statistics (for the backfill script)."""
        stmt = self._select(Chunk.id, Chunk.text).where(Chunk.term_freqs.is_(None)).order_by(Chunk.id).limit(limit)
        return [(r[0], r[1]) for r in (await self._session.execute(stmt)).all()]

    async def set_term_stats(self, chunk_id: uuid.UUID, freqs: dict[str, int], count: int) -> None:
        stmt = update(Chunk).where(self._in_scope(Chunk), Chunk.id == chunk_id).values(term_freqs=freqs, term_count=count)
        await self._session.execute(stmt.execution_options(synchronize_session=False, **{OPTION: MARK}))
