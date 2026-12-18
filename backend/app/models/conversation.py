import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, WorkspaceOwned, fk, uuid_pk


class Conversation(WorkspaceOwned, Timestamps, Base):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = uuid_pk()
    knowledge_base_id: Mapped[uuid.UUID] = fk('knowledge_bases.id')
    title: Mapped[str | None] = mapped_column(Text, nullable=True, server_default=text("'New conversation'"))
    message_count: Mapped[int | None] = mapped_column(Integer, nullable=True, server_default=text('0'))
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    config: Mapped[dict | list] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
