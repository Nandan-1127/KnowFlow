"""Workspaces are the scope itself, so they are scoped by user instead."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Workspace
from app.repositories.base import writing
from app.repositories.scope import MARK, OPTION, NotInWorkspace


class WorkspaceRepository:
    def __init__(self, session: AsyncSession, user_id: uuid.UUID):
        if user_id is None:
            raise ValueError("user_id is required")
        self._session, self._user_id = session, user_id

    def _select(self):
        return select(Workspace).where(Workspace.user_id == self._user_id).execution_options(**{OPTION: MARK})

    async def list(self) -> list[Workspace]:
        return list(await self._session.scalars(self._select().order_by(Workspace.created_date.desc())))

    async def require(self, id: uuid.UUID) -> Workspace:
        row = await self._session.scalar(self._select().where(Workspace.id == id))
        if row is None:
            raise NotInWorkspace("workspace not found")
        return row

    async def add(self, name: str, description: str = "") -> Workspace:
        row = Workspace(user_id=self._user_id, name=name, description=description)
        async with writing(self._session):
            self._session.add(row)
        return row

    async def update(self, id: uuid.UUID, *, name: str | None = None, description: str | None = None) -> Workspace:
        row = await self.require(id)
        async with writing(self._session):
            if name is not None:
                row.name = name
            if description is not None:
                row.description = description
        return row

    async def delete(self, id: uuid.UUID) -> None:
        row = await self.require(id)
        async with writing(self._session):
            await self._session.delete(row)
