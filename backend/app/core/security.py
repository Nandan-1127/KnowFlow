"""Password hashing, access JWTs and opaque tokens."""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

ALGORITHM = "HS256"
_hasher = PasswordHasher()  # argon2id with the library's default cost
# Checked when the email is unknown, so that login takes about as long either way.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def _secret() -> str:
    secret = get_settings().jwt_secret
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 characters. See .env.example.")
    return secret


def check_secret() -> None:
    _secret()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def create_access_token(user_id: uuid.UUID, lifetime: timedelta | None = None) -> str:
    now = datetime.now(timezone.utc)
    lifetime = lifetime or timedelta(minutes=get_settings().access_token_minutes)
    claims = {"sub": str(user_id), "type": "access", "iat": now, "exp": now + lifetime}
    return jwt.encode(claims, _secret(), algorithm=ALGORITHM)


def read_access_token(token: str) -> uuid.UUID | None:
    try:
        claims = jwt.decode(token, _secret(), algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
        return uuid.UUID(claims["sub"]) if claims.get("type") == "access" else None
    except (jwt.InvalidTokenError, ValueError):
        return None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """A fast hash is enough here: the input is 256 random bits, not a guessable password."""
    return hashlib.sha256(token.encode()).hexdigest()
