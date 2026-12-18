"""Uploads belong to a user, so this repository filters by user_id (like WorkspaceRepository)."""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Upload


class UploadRepository:
    def __init__(self, session: AsyncSession, user_id: uuid.UUID):
        if user_id is None:
            raise ValueError("user_id is required")
        self._session, self._user_id = session, user_id

    async def get(self, id: uuid.UUID) -> Upload | None:
        return await self._session.scalar(select(Upload).where(Upload.id == id, Upload.user_id == self._user_id))

    async def add(self, *, storage_key: str, original_name: str, size_bytes: int, content_type: str) -> Upload:
        row = Upload(user_id=self._user_id, storage_key=storage_key, original_name=original_name,
                     size_bytes=size_bytes, content_type=content_type)
        self._session.add(row)
        await self._session.flush()
        return row

    async def delete_by_keys(self, keys: list[str]) -> None:
        if keys:
            await self._session.execute(
                delete(Upload).where(Upload.user_id == self._user_id, Upload.storage_key.in_(keys)))
