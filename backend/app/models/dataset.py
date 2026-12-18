import uuid

from sqlalchemy import Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, WorkspaceOwned, fk, uuid_pk


class EvaluationDataset(WorkspaceOwned, Timestamps, Base):
    __tablename__ = "evaluation_datasets"

    id: Mapped[uuid.UUID] = uuid_pk()
    knowledge_base_id: Mapped[uuid.UUID] = fk('knowledge_bases.id')
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    questions: Mapped[dict | list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
