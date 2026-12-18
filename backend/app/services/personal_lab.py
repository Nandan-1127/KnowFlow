import uuid

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.repositories.workspaces import WorkspaceRepository


async def seed_on_first_login(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Create "Personal Lab" once per user. The caller commits.

    Claiming the marker locks the user row, so a concurrent first login waits and then claims nothing.
    """
    claimed = await db.scalar(
        update(User)
        .where(User.id == user_id, User.personal_lab_seeded_at.is_(None))
        .values(personal_lab_seeded_at=func.now())
        .returning(User.id))
    if claimed:
        await WorkspaceRepository(db, user_id).add("Personal Lab", "Default experimentation workspace")
