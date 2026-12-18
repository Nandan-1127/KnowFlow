import uuid

from sqlalchemy import CheckConstraint, Index, Integer, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Created, WorkspaceOwned, fk, uuid_pk


class Message(WorkspaceOwned, Created, Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role in ('user','assistant')", name="messages_role_check"),
        Index("ix_messages_conversation_created", "conversation_id", "created_date"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    conversation_id: Mapped[uuid.UUID] = fk('conversations.id')
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    citations: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True, server_default=text("'[]'::jsonb"))
    evidence: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True, server_default=text("'[]'::jsonb"))
    analysis: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)
    trace_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
