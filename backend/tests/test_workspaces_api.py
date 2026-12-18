import uuid

import pytest

from app.repositories.scope import NotInWorkspace, open_scope
from app.repositories.workspaces import WorkspaceRepository
from tests.test_auth import bearer, login, register


async def sign_up(client, email):
    user_id = (await register(client, email=email)).json()["id"]
    token = (await login(client, email=email)).json()["access_token"]
    return uuid.UUID(user_id), bearer(token)


async def names(client, headers):
    return [w["name"] for w in (await client.get("/workspaces", headers=headers)).json()]


async def test_requires_authentication(client):
    assert (await client.get("/workspaces")).status_code == 401
    assert (await client.post("/workspaces", json={"name": "x"})).status_code == 401


async def test_personal_lab_is_seeded_once_by_login(client):
    await register(client)
    token = (await login(client)).json()["access_token"]
    await login(client)
    await login(client)
    assert await names(client, bearer(token)) == ["Personal Lab"]


async def test_get_creates_nothing(client):
    user_id, headers = await sign_up(client, "a@example.com")
    async with client.sessions() as db:
        repo = WorkspaceRepository(db, user_id)
        await repo.delete((await repo.list())[0].id)
        await db.commit()
    assert await names(client, headers) == []
    await login(client, email="a@example.com")  # not a first login, so no new seed
    assert await names(client, headers) == []


async def test_user_b_sees_nothing_of_user_a(make_client):
    a, b = make_client(), make_client()
    a_id, a_headers = await sign_up(a, "a@example.com")
    b_id, b_headers = await sign_up(b, "b@example.com")
    created = await a.post("/workspaces", headers=a_headers, json={"name": "A secret"})
    assert created.status_code == 201
    a_list = (await a.get("/workspaces", headers=a_headers)).json()
    b_list = (await b.get("/workspaces", headers=b_headers)).json()
    a_ids = {w["id"] for w in a_list}
    assert len(a_ids) == 2 and len(b_list) == 1
    assert a_ids.isdisjoint({w["id"] for w in b_list})
    assert "A secret" not in str(b_list)

    # By id. There is no HTTP route for a single workspace yet, so this goes through
    # the same repository and scope calls that such a route would have to use.
    async with b.sessions() as db:
        for workspace_id in map(uuid.UUID, a_ids):
            with pytest.raises(NotInWorkspace):
                await WorkspaceRepository(db, b_id).require(workspace_id)
            with pytest.raises(NotInWorkspace):
                await open_scope(db, b_id, workspace_id)
            assert await WorkspaceRepository(db, a_id).require(workspace_id)


async def test_create_validates_and_ignores_owner_field(make_client):
    a, b = make_client(), make_client()
    a_id, a_headers = await sign_up(a, "a@example.com")
    _, b_headers = await sign_up(b, "b@example.com")
    assert (await b.post("/workspaces", headers=b_headers, json={"name": "  "})).status_code == 422
    response = await b.post("/workspaces", headers=b_headers, json={"name": "mine", "user_id": str(a_id)})
    assert response.status_code == 201
    assert "mine" not in await names(a, a_headers)
    assert "mine" in await names(b, b_headers)
