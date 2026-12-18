"""Database tests run against a separate "<db>_test" database that is wiped on each run."""

import asyncio
import os
import uuid
from pathlib import Path

import httpx
import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.core.config import get_settings
from app.core.deps import session_factory
from app.main import app
from app.models import User
from app.repositories.scope import open_scope
from app.repositories.workspaces import WorkspaceRepository

BACKEND = Path(__file__).resolve().parents[1]

# Environment variables win over .env, so a developer's local settings cannot change test results.
os.environ.update(JWT_SECRET="test-only-secret-" + "x" * 32, COOKIE_SECURE="false",
                  ACCESS_TOKEN_MINUTES="15", FRONTEND_URL="http://localhost:5173")
get_settings.cache_clear()


def _test_url():
    base = make_url(get_settings().database_url)
    url = make_url(os.environ["TEST_DATABASE_URL"]) if "TEST_DATABASE_URL" in os.environ else base.set(
        database=f"{base.database}_test")
    if not url.database.endswith("_test"):
        raise RuntimeError("Refusing to wipe a database whose name does not end in _test")
    return url


async def _reset(url):
    admin = create_async_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool)
    async with admin.connect() as c:
        if not await c.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}):
            await c.execute(text(f'CREATE DATABASE "{url.database}"'))
    await admin.dispose()
    engine = create_async_engine(url, poolclass=NullPool)
    async with engine.begin() as c:  # leave it truly empty, extensions included
        for statement in ("DROP SCHEMA public CASCADE", "CREATE SCHEMA public"):
            await c.execute(text(statement))
    await engine.dispose()


@pytest.fixture(scope="session")
def database_url():
    url = _test_url()
    asyncio.run(_reset(url))
    rendered = url.render_as_string(hide_password=False)
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", rendered.replace("%", "%%"))
    command.upgrade(config, "head")
    return rendered


@pytest.fixture
async def session(database_url):
    """Everything a test does is rolled back."""
    engine = create_async_engine(database_url, poolclass=NullPool)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        async with AsyncSession(connection, expire_on_commit=False) as db:
            yield db
        await transaction.rollback()
    await engine.dispose()


@pytest.fixture
async def make_client(database_url):
    """HTTP clients (separate cookie jars) sharing one transaction that is rolled back afterwards."""
    engine = create_async_engine(database_url, poolclass=NullPool)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        maker = async_sessionmaker(bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint")
        app.dependency_overrides[session_factory] = lambda: maker
        clients = []

        def make():
            clients.append(httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test"))
            clients[-1].sessions = maker
            return clients[-1]

        yield make
        for client in clients:
            await client.aclose()
        app.dependency_overrides.clear()
        await transaction.rollback()
    await engine.dispose()


@pytest.fixture
def client(make_client):
    return make_client()


async def make_tenant(session):
    user = User(email=f"{uuid.uuid4().hex}@example.test", password_hash="not-a-real-hash")
    session.add(user)
    await session.flush()
    workspace = await WorkspaceRepository(session, user.id).add("w")
    return user, workspace, await open_scope(session, user.id, workspace.id)


@pytest.fixture(autouse=True)
def storage_dir(tmp_path, monkeypatch):
    """Every test stores uploads in its own temp folder, never in the repo's var/uploads."""
    folder = tmp_path / "uploads"
    monkeypatch.setattr(get_settings(), "storage_dir", str(folder))
    return folder


def pytest_collection_modifyitems(config, items):
    """Tests marked `models` need the real ML models (extra `ml` plus downloads): run them with RUN_MODEL_TESTS=1."""
    if os.environ.get("RUN_MODEL_TESTS") == "1":
        return
    skip = pytest.mark.skip(reason="needs the real models; set RUN_MODEL_TESTS=1 (see README.md)")
    for item in items:
        if "models" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _fake_encoder():
    """No test may load a real model (no ML packages, no downloads): every semantic id gets the FAKE encoder.
    Individual tests install their own factory with set_encoder_factory when they need to count or fail loads."""
    from app.services.rag.embeddings import set_encoder_factory
    from tests.fakes import FakeEncoder

    set_encoder_factory(lambda spec: FakeEncoder(spec.dims))
    yield
    set_encoder_factory(None)
