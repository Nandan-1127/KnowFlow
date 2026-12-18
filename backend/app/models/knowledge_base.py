import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, WorkspaceOwned, fk, uuid_pk


class KnowledgeBase(WorkspaceOwned, Timestamps, Base):
    __tablename__ = "knowledge_bases"
    __table_args__ = (
        Index("ix_knowledge_bases_workspace_created", "workspace_id", text("created_date DESC")),
        Index("ix_knowledge_bases_parent", "parent_kb_id", postgresql_where=text("parent_kb_id IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True, server_default=text("''"))
    chunking_strategy: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'recursive'"))
    chunk_size: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('800'))
    chunk_overlap: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('120'))
    embedding_model: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'semantic-minilm'"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'empty'"))
    document_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    last_indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Re-embedding job: the model being embedded now (NULL = idle) and why the last job failed.
    embedding_target: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Shadow KBs: a hidden copy of a parent KB with a different chunking or
    # embedding setting, built by the normal ingestion pipeline. Deleting the parent deletes its shadows (FK cascade).
    is_shadow: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    parent_kb_id: Mapped[uuid.UUID | None] = fk("knowledge_bases.id", nullable=True)
