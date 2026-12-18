import uuid
from contextlib import asynccontextmanager
from typing import Any, Generic, TypeVar

from sqlalchemy import Column, TextClause, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import visitors

from app.models import Chunk, Conversation, Document, EvaluationDataset, KnowledgeBase, Trace
from app.repositories.scope import MARK, OPTION, NotInWorkspace, WorkspaceScope

ModelT = TypeVar("ModelT")

# id columns that must point at a row in the SAME workspace (the schema's FKs cannot enforce that).
REFERENCES = {
    "knowledge_base_id": KnowledgeBase,
    "default_knowledge_base_id": KnowledgeBase,
    "parent_kb_id": KnowledgeBase,
    "document_id": Document,
    "conversation_id": Conversation,
    "dataset_id": EvaluationDataset,
    "trace_id": Trace,
    "chunk_id": Chunk,
}


@asynccontextmanager
async def writing(session: AsyncSession):
    """Flush inside this block is allowed by the guard. Pending changes made outside are flushed first."""
    await session.flush()  # raises if something was modified outside a repository
    session.info[OPTION] = MARK
    try:
        yield
        await session.flush()
    finally:
        session.info.pop(OPTION, None)


class ScopedRepository(Generic[ModelT]):
    """Base for every workspace-owned table. There is no unscoped constructor or method."""

    model: type[ModelT]

    def __init__(self, session: AsyncSession, scope: WorkspaceScope):
        if not isinstance(scope, WorkspaceScope):
            raise TypeError("A WorkspaceScope from open_scope() is required.")
        self._session = session
        self._scope = scope

    def _in_scope(self, model: type) -> Any:
        return model.workspace_id == self._scope.workspace_id

    def _select(self, *entities: Any):
        stmt = select(*(entities or (self.model,))).where(self._in_scope(self.model))
        return stmt.execution_options(**{OPTION: MARK})

    def _check_clauses(self, *clauses: Any) -> None:
        """Caller filters may only use this model's columns: no raw SQL (it could OR past the scope), no subqueries."""
        own = self.model.__table__
        for clause in clauses:
            for node in visitors.iterate(clause):
                raw = isinstance(node, TextClause) or getattr(node, "is_literal", False)
                if raw or (isinstance(node, Column) and node.table is not own):
                    raise ValueError("filters may only use this model's own columns")

    async def get(self, id: uuid.UUID) -> ModelT | None:
        return await self._session.scalar(self._select().where(self.model.id == id))

    async def require(self, id: uuid.UUID) -> ModelT:
        row = await self.get(id)
        if row is None:
            raise NotInWorkspace(f"{self.model.__name__} not found")
        return row

    async def list(self, *where: Any, order_by: Any = None, limit: int | None = None,
                   offset: int | None = None) -> list[ModelT]:
        order = self.model.created_date.desc() if order_by is None else order_by
        self._check_clauses(*where, order)
        stmt = self._select().where(*where).order_by(order).limit(limit).offset(offset)
        return list(await self._session.scalars(stmt))

    async def count(self, *where: Any) -> int:
        self._check_clauses(*where)
        return await self._session.scalar(self._select(func.count(self.model.id)).where(*where))

    async def _check_references(self, values: dict) -> None:
        for name, target in REFERENCES.items():
            if values.get(name) is not None:
                stmt = select(target.id).where(target.id == values[name], self._in_scope(target))
                if await self._session.scalar(stmt.execution_options(**{OPTION: MARK})) is None:
                    raise NotInWorkspace(f"{name} not found")

    def _reject(self, values: dict, *names: str) -> None:
        bad = [n for n in names if n in values]
        if bad:
            raise ValueError(f"{bad} cannot be set by the caller")

    async def add(self, **values: Any) -> ModelT:
        self._reject(values, "workspace_id")
        await self._check_references(values)
        row = self.model(workspace_id=self._scope.workspace_id, **values)
        async with writing(self._session):
            self._session.add(row)
        return row

    async def update(self, id: uuid.UUID, **values: Any) -> ModelT:
        self._reject(values, "id", "workspace_id")
        unknown = set(values) - set(self.model.__table__.columns.keys())
        if unknown:
            raise ValueError(f"unknown columns: {sorted(unknown)}")
        await self._check_references(values)
        row = await self.require(id)
        async with writing(self._session):
            for key, value in values.items():
                setattr(row, key, value)
        return row

    async def delete(self, id: uuid.UUID) -> None:
        row = await self.require(id)
        async with writing(self._session):
            await self._session.delete(row)
