import uuid
from decimal import Decimal

from sqlalchemy import Boolean, Index, Integer, Numeric, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Created, WorkspaceOwned, fk, uuid_pk


class EvaluationRun(WorkspaceOwned, Created, Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        Index("ix_evaluation_runs_dataset_created", "dataset_id", text("created_date DESC")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    dataset_id: Mapped[uuid.UUID] = fk('evaluation_datasets.id')
    knowledge_base_id: Mapped[uuid.UUID | None] = fk('knowledge_bases.id', "SET NULL", nullable=True)
    name: Mapped[str | None] = mapped_column(Text, nullable=True)
    config: Mapped[dict | list] = mapped_column(JSONB, nullable=False)
    metrics: Mapped[dict | list] = mapped_column(JSONB, nullable=False)
    per_question: Mapped[dict | list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    llm_eval: Mapped[bool | None] = mapped_column(Boolean, nullable=True, server_default=text('false'))
    llm_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'complete'"))
    total_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    chunk_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
