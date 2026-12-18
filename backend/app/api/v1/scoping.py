"""Turns 'not yours or not there' into one 404, and hands out the WorkspaceScope the repositories need."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.repositories.locate import workspace_of
from app.repositories.scope import NotInWorkspace, WorkspaceScope, open_scope


def not_found(what: str = "Not found") -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, what)


async def scope_for_workspace(db: AsyncSession, user: User, workspace_id: uuid.UUID) -> WorkspaceScope:
    try:
        return await open_scope(db, user.id, workspace_id)
    except NotInWorkspace:
        raise not_found("Workspace not found") from None


async def scope_for(db: AsyncSession, user: User, model: type, id: uuid.UUID) -> WorkspaceScope:
    workspace_id = await workspace_of(db, user.id, model, id)
    if workspace_id is None:
        raise not_found(f"{model.__name__} not found")
    return await open_scope(db, user.id, workspace_id)
