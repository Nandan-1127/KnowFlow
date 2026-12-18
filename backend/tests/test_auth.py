import logging
import re
from datetime import timedelta

from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.core.security import create_access_token, token_hash
from app.models import PasswordResetToken, RefreshToken, User

COOKIE = "knowflow_refresh"
EMAIL, PASSWORD, NEW_PASSWORD = "ada@example.com", "correct horse 1", "battery staple 2"


async def register(client, email=EMAIL, password=PASSWORD):
    return await client.post("/auth/register", json={"email": email, "password": password})


async def login(client, email=EMAIL, password=PASSWORD):
    return await client.post("/auth/login", json={"email": email, "password": password})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


async def refresh_with(client, token):
    """Present one specific refresh token, whatever the client's cookie jar holds."""
    client.cookies.clear()
    return await client.post("/auth/refresh", headers={"Cookie": f"{COOKIE}={token}"})


async def reset_token(client, caplog, email=EMAIL):
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        response = await client.post("/auth/forgot-password", json={"email": email})
    assert response.status_code == 200
    return re.search(r"reset-password\?token=([\w-]+)", caplog.text).group(1)


async def test_register_stores_argon2id_and_rejects_duplicates(client):
    response = await register(client)
    assert response.status_code == 201
    assert set(response.json()) == {"id", "email", "full_name", "role"}
    async with client.sessions() as db:
        assert (await db.scalar(select(User.password_hash))).startswith("$argon2id$")
    assert (await register(client, email=EMAIL.upper())).status_code == 409
    assert (await register(client, email="b@example.com", password="short")).status_code == 422


async def test_login_and_me(client):
    await register(client)
    response = await login(client, email=EMAIL.upper())
    assert response.status_code == 200
    assert response.json()["expires_in"] == 900
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "secure" not in cookie
    me = await client.get("/auth/me", headers=bearer(response.json()["access_token"]))
    assert me.json()["email"] == EMAIL


async def test_secure_flag_follows_setting(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "cookie_secure", True)
    await register(client)
    assert "; secure" in (await login(client)).headers["set-cookie"].lower()


async def test_wrong_password_and_unknown_email_look_the_same(client):
    await register(client)
    wrong = await login(client, password="not the password")
    unknown = await login(client, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert "set-cookie" not in wrong.headers


async def test_bad_or_expired_access_token(client):
    user_id = (await register(client)).json()["id"]
    expired = create_access_token(user_id, lifetime=timedelta(seconds=-1))
    for headers in ({}, bearer("nonsense"), bearer(expired)):
        assert (await client.get("/auth/me", headers=headers)).status_code == 401


async def test_refresh_rotates(client):
    await register(client)
    await login(client)
    old = client.cookies[COOKIE]
    response = await client.post("/auth/refresh")
    assert response.status_code == 200
    new = client.cookies[COOKIE]
    assert new != old
    async with client.sessions() as db:
        stored = set(await db.scalars(select(RefreshToken.token_hash)))
    assert stored == {token_hash(old), token_hash(new)}  # hashes only
    assert (await client.get("/auth/me", headers=bearer(response.json()["access_token"]))).status_code == 200
    assert (await refresh_with(client, old)).status_code == 401
    assert (await refresh_with(client, new)).status_code == 200


async def test_expired_refresh_token(client):
    await register(client)
    await login(client)
    async with client.sessions() as db:
        await db.execute(update(RefreshToken).values(expires_at=func.now() - timedelta(seconds=1)))
        await db.commit()
    assert (await client.post("/auth/refresh")).status_code == 401


async def test_logout_invalidates_refresh_token(client):
    await register(client)
    await login(client)
    token = client.cookies[COOKIE]
    response = await client.post("/auth/logout")
    assert response.status_code == 204
    assert COOKIE not in client.cookies
    assert (await refresh_with(client, token)).status_code == 401


async def test_forgot_password_does_not_reveal_accounts(client, caplog):
    await register(client)
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        unknown = await client.post("/auth/forgot-password", json={"email": "nobody@example.com"})
        assert "reset-password" not in caplog.text
        known = await client.post("/auth/forgot-password", json={"email": EMAIL})
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert "http://localhost:5173/reset-password?token=" in caplog.text


async def test_reset_flow_is_single_use_and_ends_sessions(client, caplog):
    await register(client)
    await login(client)
    session_token = client.cookies[COOKIE]
    token = await reset_token(client, caplog)
    body = {"token": token, "password": NEW_PASSWORD}
    assert (await client.post("/auth/reset-password", json=body)).status_code == 204
    assert (await client.post("/auth/reset-password", json=body)).status_code == 400
    assert (await refresh_with(client, session_token)).status_code == 401
    assert (await login(client)).status_code == 401
    assert (await login(client, password=NEW_PASSWORD)).status_code == 200


async def test_newer_reset_link_replaces_older(client, caplog):
    await register(client)
    first = await reset_token(client, caplog)
    second = await reset_token(client, caplog)
    assert (await client.post("/auth/reset-password",
                              json={"token": first, "password": NEW_PASSWORD})).status_code == 400
    assert (await client.post("/auth/reset-password",
                              json={"token": second, "password": NEW_PASSWORD})).status_code == 204


async def test_expired_reset_token(client, caplog):
    await register(client)
    token = await reset_token(client, caplog)
    async with client.sessions() as db:
        await db.execute(update(PasswordResetToken).values(expires_at=func.now() - timedelta(seconds=1)))
        await db.commit()
    response = await client.post("/auth/reset-password", json={"token": token, "password": NEW_PASSWORD})
    assert response.status_code == 400
    assert (await login(client)).status_code == 200  # password unchanged


async def test_registration_open_by_default(client):
    assert get_settings().allow_registration is True
    assert (await register(client)).status_code == 201


async def test_registration_closed_returns_403_with_message(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_registration", False)
    response = await register(client)
    assert response.status_code == 403
    assert response.json()["detail"] == "Registration is disabled on this server. Ask the administrator for an account."
    # nothing was created: once the switch is back on the same email can register
    monkeypatch.setattr(get_settings(), "allow_registration", True)
    assert (await register(client)).status_code == 201


async def test_login_still_works_when_registration_is_closed(client, monkeypatch):
    await register(client)
    monkeypatch.setattr(get_settings(), "allow_registration", False)
    assert (await client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})).status_code == 200
