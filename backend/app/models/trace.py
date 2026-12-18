import uuid

from sqlalchemy import CheckConstraint, Index, Integer, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Created, WorkspaceOwned, uuid_pk


class Trace(WorkspaceOwned, Created, Base):
    __tablename__ = "traces"
    __table_args__ = (
        CheckConstraint("kind in ('assistant','studio','evaluation')", name="traces_kind_check"),
        CheckConstraint("status in ('ok','warning','error')", name="traces_status_check"),
        Index("ix_traces_workspace_created", "workspace_id", text("created_date DESC")),
        Index("ix_traces_workspace_kind_status", "workspace_id", "kind", "status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ok'"))
    query: Mapped[str | None] = mapped_column(Text, nullable=True)
    knowledge_base_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    total_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    retrieval_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rerank_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    generation_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    candidate_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evidence_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    retries: Mapped[int | None] = mapped_column(Integer, nullable=True, server_default=text('0'))
    nodes: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True, server_default=text("'[]'::jsonb"))
    config: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)
    models: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)
    classification: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)
    subqueries: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True, server_default=text("'[]'::jsonb"))
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
