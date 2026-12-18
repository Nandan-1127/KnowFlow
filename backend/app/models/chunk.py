import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import ForeignKey, Index, Integer, SmallInteger, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Created, WorkspaceOwned, fk, uuid_pk


class Chunk(WorkspaceOwned, Created, Base):
    __tablename__ = "chunks"
    __table_args__ = (
        Index("ix_chunks_kb_index", "knowledge_base_id", "chunk_index"),
        Index("ix_chunks_document_id", "document_id"),
        Index("ix_chunks_text_fts", text("to_tsvector('english', text)"), postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    knowledge_base_id: Mapped[uuid.UUID] = fk('knowledge_bases.id')
    document_id: Mapped[uuid.UUID] = fk('documents.id')
    document_name: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section: Mapped[str | None] = mapped_column(Text, nullable=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    char_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    token_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunking_strategy: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(Text, nullable=True)
    # BM25 statistics (migration 0004): legacy-tokenizer term -> count, and the token total.
    # NULL = not computed yet (chunks from before 0004 until the backfill script has run).
    term_freqs: Mapped[dict[str, int] | None] = mapped_column(JSONB, nullable=True)
    term_count: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ChunkEmbedding(Base):
    """One row per (chunk, model). Scoped through its chunk (no workspace_id)."""

    __tablename__ = "chunk_embeddings"
    __table_args__ = (
        Index("ix_chunk_embeddings_hnsw", "embedding", postgresql_using="hnsw",
              postgresql_ops={"embedding": "vector_cosine_ops"}),
    )

    chunk_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(Text, primary_key=True)
    dims: Mapped[int] = mapped_column(SmallInteger, nullable=False)  # real size before zero-padding
    embedding: Mapped[list[float]] = mapped_column(Vector(384), nullable=False)
