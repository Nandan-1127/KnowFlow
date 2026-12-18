import logging

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Response, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.deps import get_current_user, get_db, session_factory, unauthorized
from app.core.security import create_access_token, hash_password, verify_password
from app.models import User
from app.repositories import auth as repo
from app.schemas.auth import AccessToken, ForgotPassword, Login, Message, Register, ResetPassword, UserOut
from app.services.personal_lab import seed_on_first_login

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger("uvicorn.error")  # the logger uvicorn actually prints

REFRESH_COOKIE = "knowflow_refresh"
REGISTRATION_CLOSED = "Registration is disabled on this server. Ask the administrator for an account."
FORGOT_MESSAGE = "If an account exists for that email, a reset link has been created."


def _cookie_attributes() -> dict:
    # path "/": behind the Vite proxy the browser sees /api/auth/..., so "/auth" would never be sent.
    return {"path": "/", "httponly": True, "samesite": "lax", "secure": get_settings().cookie_secure}


def _start_session(response: Response, user_id, refresh_token: str) -> AccessToken:
    settings = get_settings()
    response.set_cookie(REFRESH_COOKIE, refresh_token, max_age=settings.refresh_token_days * 86400,
                        **_cookie_attributes())
    response.headers["Cache-Control"] = "no-store"
    return AccessToken(access_token=create_access_token(user_id), expires_in=settings.access_token_minutes * 60)


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(body: Register, db: AsyncSession = Depends(get_db)):
    """Creates the account only. Log in afterwards. The email address is not verified."""
    if not get_settings().allow_registration:
        raise HTTPException(status.HTTP_403_FORBIDDEN, REGISTRATION_CLOSED)
    taken = HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    if await repo.find_user(db, body.email):
        raise taken
    password_hash = await run_in_threadpool(hash_password, body.password)
    user = User(email=body.email, password_hash=password_hash, full_name=body.full_name)
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:  # two registrations at once
        raise taken from None
    return user


@router.post("/login", response_model=AccessToken)
async def login(body: Login, response: Response, db: AsyncSession = Depends(get_db)):
    user = await repo.find_user(db, body.email)
    if not await run_in_threadpool(verify_password, body.password, user.password_hash if user else None):
        raise unauthorized("Incorrect email or password")
    await seed_on_first_login(db, user.id)
    refresh_token = await repo.issue_refresh_token(db, user.id)
    await db.commit()
    return _start_session(response, user.id, refresh_token)


@router.post("/refresh", response_model=AccessToken)
async def refresh(
    response: Response,
    token: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
    db: AsyncSession = Depends(get_db),
):
    """Uses the cookie once and replaces it."""
    user_id = await repo.spend_refresh_token(db, token) if token else None
    if user_id is None:
        raise unauthorized("Invalid or expired refresh token")
    new_refresh = await repo.issue_refresh_token(db, user_id)
    await db.commit()
    return _start_session(response, user_id, new_refresh)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    token: str | None = Cookie(default=None, alias=REFRESH_COOKIE),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Revokes this session's refresh token. An access token already issued lasts until it expires."""
    if token:
        await repo.spend_refresh_token(db, token)
        await db.commit()
    response.delete_cookie(REFRESH_COOKIE, **_cookie_attributes())


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return user


async def _log_reset_link(maker: async_sessionmaker[AsyncSession], email: str) -> None:
    async with maker() as db:
        user = await repo.find_user(db, email)
        if user is None:
            return
        token = await repo.issue_reset_token(db, user.id)
        await db.commit()
    log.warning("Password reset link (no email service): %s/reset-password?token=%s",
                get_settings().frontend_url.rstrip("/"), token)


@router.post("/forgot-password", response_model=Message)
async def forgot_password(
    body: ForgotPassword,
    background: BackgroundTasks,
    maker: async_sessionmaker[AsyncSession] = Depends(session_factory),
):
    """No email is sent: the link is printed in the server log. The lookup runs after the response."""
    background.add_task(_log_reset_link, maker, body.email)
    return Message(message=FORGOT_MESSAGE)


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(body: ResetPassword, db: AsyncSession = Depends(get_db)) -> None:
    """Spends the token, sets the password and revokes all of the user's refresh tokens."""
    password_hash = await run_in_threadpool(hash_password, body.password)
    user_id = await repo.spend_reset_token(db, body.token)
    if user_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired reset link")
    user = await db.get(User, user_id)
    user.password_hash = password_hash
    await repo.retire_reset_tokens(db, user_id)
    await repo.revoke_all_refresh_tokens(db, user_id)
    await db.commit()
