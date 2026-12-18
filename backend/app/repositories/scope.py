"""Workspace scope and the session-level backstop.

Two layers:
1. Repositories need a WorkspaceScope, which only exists after an ownership check.
2. Any ORM query or flush on a workspace table that did not come from a repository raises.

NOT covered: raw SQL (text()), Core connections, and code that deliberately imports the private
marker. Those are review items, not something Python can forbid.
"""

import uuid

from sqlalchemy import Table, event, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import ORMExecuteState, Session
from sqlalchemy.sql import visitors

from app.db.base import Base, WorkspaceOwned
from app.models import ChunkEmbedding, Workspace

MARK = object()  # private: identifies statements and flushes issued by repositories
OPTION = "knowflow_scoped"
_KEY = object()


class UnscopedQueryError(RuntimeError):
    pass


class NotInWorkspace(LookupError):
    """The row does not exist in this scope (deliberately the same for 'missing' and 'someone else's')."""


class WorkspaceScope:
    __slots__ = ("_user_id", "_workspace_id")

    def __init__(self, key: object, user_id: uuid.UUID, workspace_id: uuid.UUID):
        if key is not _KEY:
            raise UnscopedQueryError("Use open_scope(); a scope cannot be constructed directly.")
        self._user_id, self._workspace_id = user_id, workspace_id

    user_id = property(lambda self: self._user_id)
    workspace_id = property(lambda self: self._workspace_id)


async def open_scope(session: AsyncSession, user_id: uuid.UUID, workspace_id: uuid.UUID) -> WorkspaceScope:
    """The only way to get a scope: the workspace must belong to the user."""
    if user_id is None or workspace_id is None:
        raise NotInWorkspace("workspace not found")
    stmt = select(Workspace.id).where(Workspace.id == workspace_id, Workspace.user_id == user_id)
    if await session.scalar(stmt.execution_options(**{OPTION: MARK})) is None:
        raise NotInWorkspace("workspace not found")
    return WorkspaceScope(_KEY, user_id, workspace_id)


def _is_protected(cls: type) -> bool:
    return issubclass(cls, (WorkspaceOwned, Workspace, ChunkEmbedding))


def _protected_tables() -> set[str]:
    return {m.local_table.name for m in Base.registry.mappers if _is_protected(m.class_)}


@event.listens_for(Session, "do_orm_execute")
def _guard_query(state: ORMExecuteState) -> None:
    if state.execution_options.get(OPTION) is MARK:
        return
    protected = _protected_tables()
    touched = {m.local_table.name for m in state.all_mappers}
    for node in visitors.iterate(state.statement):
        if isinstance(node, Table):
            touched.add(node.name)
        table = getattr(node, "table", None)
        if isinstance(table, Table):
            touched.add(table.name)
    if touched & protected:
        raise UnscopedQueryError(f"Unscoped query on {sorted(touched & protected)}; use a repository.")


@event.listens_for(Session, "before_flush")
def _guard_flush(session: Session, *_) -> None:
    if session.info.get(OPTION) is MARK:
        return
    for obj in [*session.new, *session.dirty, *session.deleted]:
        if _is_protected(type(obj)):
            raise UnscopedQueryError(f"Unscoped write of {type(obj).__name__}; use a repository.")
