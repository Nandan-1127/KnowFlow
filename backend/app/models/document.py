import uuid

from sqlalchemy import ARRAY, BigInteger, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, WorkspaceOwned, fk, uuid_pk


class Document(WorkspaceOwned, Timestamps, Base):
    __tablename__ = "documents"
    __table_args__ = (
        Index("ix_documents_kb_created", "knowledge_base_id", text("created_date DESC")),
        # One uploaded file backs at most one document; NULL for pasted text.
        Index("ix_documents_storage_key", "storage_key", unique=True, postgresql_where=text("storage_key IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    knowledge_base_id: Mapped[uuid.UUID] = fk('knowledge_bases.id')
    name: Mapped[str] = mapped_column(Text, nullable=False)
    file_type: Mapped[str] = mapped_column(Text, nullable=False)
    storage_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True, server_default=text('0'))
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'queued'"))
    chunk_count: Mapped[int | None] = mapped_column(Integer, nullable=True, server_default=text('0'))
    char_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sections: Mapped[list[str] | None] = mapped_column(ARRAY(Text), nullable=True, server_default=text("'{}'"))
    chunking_strategy: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(Text, nullable=True)
    processing_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True, server_default=text("''"))
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
