from collections.abc import AsyncIterator

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.security import read_access_token
from app.db.session import get_sessionmaker
from app.models import User

_bearer = HTTPBearer(auto_error=False)


def session_factory() -> async_sessionmaker[AsyncSession]:
    """Tests override this one dependency."""
    return get_sessionmaker()


async def get_db(maker: async_sessionmaker[AsyncSession] = Depends(session_factory)) -> AsyncIterator[AsyncSession]:
    """Handlers commit explicitly; anything uncommitted is rolled back on close."""
    async with maker() as session:
        yield session


def unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    user_id = read_access_token(credentials.credentials) if credentials else None
    user = await db.get(User, user_id) if user_id else None
    if user is None:
        raise unauthorized("Not authenticated")
    return user
