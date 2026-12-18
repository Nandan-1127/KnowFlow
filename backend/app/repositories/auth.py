"""Users and their tokens. These are not workspace data, so they are not WorkspaceScope repositories.

Single-use is enforced by one UPDATE ... WHERE still-unused RETURNING, so two concurrent requests
cannot both spend the same token.
"""

import uuid
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import new_token, token_hash
from app.models import PasswordResetToken, RefreshToken, User


async def find_user(db: AsyncSession, email: str) -> User | None:
    return await db.scalar(select(User).where(User.email == email))  # citext: case-insensitive


async def _issue(db: AsyncSession, model: type, user_id: uuid.UUID, lifetime: timedelta) -> str:
    token = new_token()
    db.add(model(user_id=user_id, token_hash=token_hash(token), expires_at=func.now() + lifetime))
    await db.flush()
    return token


async def issue_refresh_token(db: AsyncSession, user_id: uuid.UUID) -> str:
    return await _issue(db, RefreshToken, user_id, timedelta(days=get_settings().refresh_token_days))


async def spend_refresh_token(db: AsyncSession, token: str) -> uuid.UUID | None:
    """Revoke a live token and return its owner; None if unknown, expired or already revoked."""
    return await db.scalar(
        update(RefreshToken)
        .where(RefreshToken.token_hash == token_hash(token), RefreshToken.revoked_at.is_(None),
               RefreshToken.expires_at > func.now())
        .values(revoked_at=func.now())
        .returning(RefreshToken.user_id))


async def revoke_all_refresh_tokens(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(update(RefreshToken).where(
        RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)).values(revoked_at=func.now()))


async def retire_reset_tokens(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(update(PasswordResetToken).where(
        PasswordResetToken.user_id == user_id, PasswordResetToken.used_at.is_(None)).values(used_at=func.now()))


async def issue_reset_token(db: AsyncSession, user_id: uuid.UUID) -> str:
    await retire_reset_tokens(db, user_id)  # only the newest link works
    return await _issue(db, PasswordResetToken, user_id, timedelta(minutes=get_settings().reset_token_minutes))


async def spend_reset_token(db: AsyncSession, token: str) -> uuid.UUID | None:
    return await db.scalar(
        update(PasswordResetToken)
        .where(PasswordResetToken.token_hash == token_hash(token), PasswordResetToken.used_at.is_(None),
               PasswordResetToken.expires_at > func.now())
        .values(used_at=func.now())
        .returning(PasswordResetToken.user_id))
