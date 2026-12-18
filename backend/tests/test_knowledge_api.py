"""uploads, knowledge bases and documents. User B must never see or touch user A's data."""

import re
import uuid

import pytest

from app.core.config import get_settings
from app.models import Chunk
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.scope import open_scope
from tests.test_workspaces_api import sign_up


async def two_users(make_client):
    a, b = make_client(), make_client()
    a_id, a_headers = await sign_up(a, "a@example.com")
    b_id, b_headers = await sign_up(b, "b@example.com")
    return (a, a_id, a_headers), (b, b_id, b_headers)


async def workspace_id(client, headers):
    return (await client.get("/workspaces", headers=headers)).json()[0]["id"]


async def new_kb(client, headers, **extra):
    body = {"workspace_id": await workspace_id(client, headers), "name": "KB", **extra}
    return await client.post("/knowledge-bases", headers=headers, json=body)


async def upload(client, headers, name="notes.txt", data=b"hello world", content_type="text/plain"):
    return await client.post("/uploads", headers=headers, files={"file": (name, data, content_type)})


def on_disk(folder):
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


# ---------- uploads ----------

async def test_upload_requires_authentication(client):
    assert (await client.post("/uploads", files={"file": ("a.txt", b"x", "text/plain")})).status_code == 401
    assert (await client.get(f"/files/{uuid.uuid4()}")).status_code == 401


async def test_upload_stores_under_a_generated_key_and_downloads_back(client, storage_dir):
    _, headers = await sign_up(client, "a@example.com")
    response = await upload(client, headers, name="My Notes.TXT", data="héllo".encode())
    assert response.status_code == 201
    body = response.json()
    assert body["original_name"] == "My Notes.TXT" and body["size_bytes"] == 6
    assert body["content_type"] == "text/plain" and "storage_key" not in body
    names = on_disk(storage_dir)
    assert len(names) == 1 and re.fullmatch(r"[0-9a-f]{32}", names[0])  # the client's name is not on disk
    got = await client.get(f"/files/{body['id']}", headers=headers)
    assert got.status_code == 200 and got.content == "héllo".encode()
    assert got.headers["content-disposition"].startswith("attachment;")
    assert got.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("name,data,ctype", [
    ("evil.exe", b"MZ\x90\x00", "application/octet-stream"),
    ("noext", b"hello", "text/plain"),
    ("fake.pdf", b"just text, not a pdf", "application/pdf"),
    ("fake.docx", b"not a zip", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ("binary.txt", b"abc\x00def", "text/plain"),
    ("latin1.md", b"caf\xe9", "text/markdown"),
])
async def test_upload_rejects_wrong_type_or_content(client, storage_dir, name, data, ctype):
    _, headers = await sign_up(client, "a@example.com")
    assert (await upload(client, headers, name, data, ctype)).status_code == 415
    assert on_disk(storage_dir) == []


async def test_upload_accepts_each_allowed_type(client):
    _, headers = await sign_up(client, "a@example.com")
    samples = {"a.pdf": b"%PDF-1.7 ...", "a.docx": b"PK\x03\x04....", "a.txt": b"text", "a.md": b"# md"}
    for name, data in samples.items():
        assert (await upload(client, headers, name, data)).status_code == 201, name


async def test_upload_rejects_empty_file(client, storage_dir):
    _, headers = await sign_up(client, "a@example.com")
    assert (await upload(client, headers, "a.txt", b"")).status_code == 400
    assert on_disk(storage_dir) == []


@pytest.mark.parametrize("name", ["../../x", "../../evil.txt", "..\\..\\evil.txt", "/etc/passwd.txt", "a/b.txt"])
async def test_upload_rejects_path_like_file_names(client, storage_dir, name):
    _, headers = await sign_up(client, "a@example.com")
    response = await upload(client, headers, name, b"payload")
    assert response.status_code in (400, 415)
    assert on_disk(storage_dir) == []
    assert not (storage_dir.parent / "evil.txt").exists() and not (storage_dir.parent.parent / "evil.txt").exists()


async def test_upload_size_limit_in_the_handler(client, storage_dir, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    _, headers = await sign_up(client, "a@example.com")
    limit = 1024 * 1024
    assert (await upload(client, headers, "ok.txt", b"a" * limit)).status_code == 201
    over = await upload(client, headers, "big.txt", b"a" * (limit + 10))  # inside the multipart slack
    assert over.status_code == 413 and "1 MB" in over.json()["detail"]
    assert len(on_disk(storage_dir)) == 1  # only the file that fit


async def test_upload_size_limit_rejects_big_bodies_early(client, storage_dir, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    _, headers = await sign_up(client, "a@example.com")
    assert (await upload(client, headers, "huge.txt", b"a" * (3 * 1024 * 1024))).status_code == 413
    assert on_disk(storage_dir) == []


async def test_upload_size_limit_counts_a_streamed_body_without_content_length(client, storage_dir, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    _, headers = await sign_up(client, "a@example.com")
    boundary = "XBOUNDARY"
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="big.txt"\r\n'
            "Content-Type: text/plain\r\n\r\n").encode()

    async def body():
        yield head
        for _ in range(48):  # 3 MB, sent in pieces with no Content-Length
            yield b"a" * 65536
        yield f"\r\n--{boundary}--\r\n".encode()

    response = await client.post(
        "/uploads", content=body(), headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"})
    assert response.status_code == 413
    assert on_disk(storage_dir) == []


async def test_file_ids_are_private_and_bad_ids_are_404(make_client):
    (a, _, ah), (b, _, bh) = await two_users(make_client)
    file_id = (await upload(a, ah)).json()["id"]
    assert (await a.get(f"/files/{file_id}", headers=ah)).status_code == 200
    assert (await b.get(f"/files/{file_id}", headers=bh)).status_code == 404
    assert (await a.get("/files/not-a-uuid", headers=ah)).status_code == 404
    assert (await a.get(f"/files/{uuid.uuid4()}", headers=ah)).status_code == 404


# ---------- knowledge bases ----------

async def test_kb_create_defaults_and_crud(client):
    _, headers = await sign_up(client, "a@example.com")
    created = await new_kb(client, headers, name="  Docs  ")
    assert created.status_code == 201
    kb = created.json()
    assert kb["name"] == "Docs" and kb["description"] == ""
    assert (kb["chunking_strategy"], kb["chunk_size"], kb["chunk_overlap"]) == ("recursive", 800, 120)
    assert (kb["embedding_model"], kb["status"], kb["document_count"], kb["chunk_count"]) == ("hashed-128", "empty", 0, 0)

    ws = kb["workspace_id"]
    assert [k["id"] for k in (await client.get(f"/workspaces/{ws}/knowledge-bases", headers=headers)).json()] == [kb["id"]]
    assert (await client.get(f"/knowledge-bases/{kb['id']}", headers=headers)).json()["name"] == "Docs"

    patched = await client.patch(f"/knowledge-bases/{kb['id']}", headers=headers, json={
        "name": "Renamed", "chunking_strategy": "fixed", "chunk_size": 400, "chunk_overlap": 50})
    assert patched.status_code == 200
    assert patched.json()["name"] == "Renamed" and patched.json()["chunk_size"] == 400
    assert patched.json()["chunking_strategy"] == "fixed" and patched.json()["document_count"] == 0

    assert (await client.delete(f"/knowledge-bases/{kb['id']}", headers=headers)).status_code == 204
    assert (await client.get(f"/knowledge-bases/{kb['id']}", headers=headers)).status_code == 404
    assert (await client.get(f"/workspaces/{ws}/knowledge-bases", headers=headers)).json() == []


@pytest.mark.parametrize("extra", [
    {"chunking_strategy": "semantic"},
    {"chunk_size": 199}, {"chunk_size": 4001}, {"chunk_size": "big"},
    {"chunk_overlap": -1}, {"chunk_overlap": 1001},
    {"chunk_size": 300, "chunk_overlap": 300},          # overlap equal to size
    {"chunk_size": 300, "chunk_overlap": 400},          # overlap larger than size
    {"chunk_overlap": 800},                             # default size 800, so overlap 800 is not smaller
    {"embedding_model": "gpt-4"},
    {"name": ""}, {"name": "x" * 121}, {"description": "x" * 401},
    {"status": "ready"}, {"document_count": 5},         # server-owned fields
])
async def test_kb_create_validation_errors(client, extra):
    _, headers = await sign_up(client, "a@example.com")
    assert (await new_kb(client, headers, **extra)).status_code == 422


async def test_kb_create_boundaries_are_accepted(client):
    _, headers = await sign_up(client, "a@example.com")
    assert (await new_kb(client, headers, chunk_size=200, chunk_overlap=199)).status_code == 201
    assert (await new_kb(client, headers, chunk_size=4000, chunk_overlap=1000)).status_code == 201
    assert (await new_kb(client, headers, chunk_size=200, chunk_overlap=0)).status_code == 201


async def test_kb_patch_validation_uses_stored_values(client):
    _, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers)).json()  # 800 / 120
    url = f"/knowledge-bases/{kb['id']}"
    assert (await client.patch(url, headers=headers, json={"chunk_overlap": 800})).status_code == 422
    assert (await client.patch(url, headers=headers, json={"chunk_size": 200, "chunk_overlap": 200})).status_code == 422
    assert (await client.patch(url, headers=headers, json={"chunk_size": 100})).status_code == 422
    assert (await client.patch(url, headers=headers, json={"name": None})).status_code == 422
    assert (await client.patch(url, headers=headers, json={"status": "ready"})).status_code == 422
    assert (await client.patch(url, headers=headers, json={"chunking_strategy": "nope"})).status_code == 422
    assert (await client.patch(url, headers=headers, json={"chunk_size": 150 + 50})).status_code == 200  # 200 > stored 120
    assert (await client.patch(url, headers=headers, json={"chunk_overlap": 200})).status_code == 422
    assert (await client.patch(url, headers=headers, json={})).status_code == 200
    unchanged = (await client.get(url, headers=headers)).json()
    assert (unchanged["chunk_size"], unchanged["chunk_overlap"]) == (200, 120)


async def test_kb_create_in_unknown_workspace_is_404(client):
    _, headers = await sign_up(client, "a@example.com")
    body = {"workspace_id": str(uuid.uuid4()), "name": "x"}
    assert (await client.post("/knowledge-bases", headers=headers, json=body)).status_code == 404


# ---------- documents ----------

async def test_full_flow_upload_kb_document_list_delete(client, storage_dir):
    _, headers = await sign_up(client, "a@example.com")
    file_id = (await upload(client, headers, "report.md", b"# Title\ntext")).json()["id"]
    kb = (await new_kb(client, headers)).json()

    created = await client.post(f"/knowledge-bases/{kb['id']}/documents", headers=headers, json={"file_id": file_id})
    assert created.status_code == 201
    doc = created.json()
    assert doc["status"] == "queued" and doc["file_type"] == "md" and doc["name"] == "report.md"
    assert doc["size_bytes"] == 12 and doc["chunk_count"] == 0 and doc["char_count"] is None
    assert "storage_key" not in doc and "text" not in doc
    assert len(on_disk(storage_dir)) == 1

    assert [d["id"] for d in (await client.get(f"/knowledge-bases/{kb['id']}/documents", headers=headers)).json()] == [doc["id"]]
    assert (await client.get(f"/knowledge-bases/{kb['id']}", headers=headers)).json()["document_count"] == 1

    # the same upload cannot back a second document
    again = await client.post(f"/knowledge-bases/{kb['id']}/documents", headers=headers, json={"file_id": file_id})
    assert again.status_code == 409
    assert (await client.get(f"/knowledge-bases/{kb['id']}", headers=headers)).json()["document_count"] == 1

    assert (await client.delete(f"/documents/{doc['id']}", headers=headers)).status_code == 204
    assert on_disk(storage_dir) == []                                              # file gone from disk
    assert (await client.get(f"/files/{file_id}", headers=headers)).status_code == 404   # upload row gone too
    assert (await client.get(f"/knowledge-bases/{kb['id']}/documents", headers=headers)).json() == []
    assert (await client.get(f"/knowledge-bases/{kb['id']}", headers=headers)).json()["document_count"] == 0
    assert (await client.delete(f"/documents/{doc['id']}", headers=headers)).status_code == 404


async def test_paste_document(client, storage_dir):
    _, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers)).json()
    url = f"/knowledge-bases/{kb['id']}/documents"
    created = await client.post(url, headers=headers, json={"file_type": "paste", "text": "héllo notes"})
    assert created.status_code == 201
    doc = created.json()
    assert (doc["status"], doc["file_type"], doc["name"], doc["size_bytes"]) == ("queued", "paste", "Pasted notes", 12)
    assert on_disk(storage_dir) == []
    titled = await client.post(url, headers=headers, json={"file_type": "paste", "text": "x", "name": "Mine"})
    assert titled.json()["name"] == "Mine"
    assert (await client.get(f"/knowledge-bases/{kb['id']}", headers=headers)).json()["document_count"] == 2
    assert (await client.delete(f"/documents/{doc['id']}", headers=headers)).status_code == 204
    assert (await client.get(f"/knowledge-bases/{kb['id']}", headers=headers)).json()["document_count"] == 1


@pytest.mark.parametrize("body", [
    {}, {"name": "only a name"}, {"file_type": "paste"}, {"file_type": "paste", "text": ""},
    {"file_type": "pdf", "text": "x"}, {"file_id": str(uuid.uuid4()), "text": "x"},
    {"file_id": str(uuid.uuid4()), "file_type": "paste", "text": "x"}, {"file_id": "nope"},
    {"file_type": "paste", "text": "x" * 400_001}, {"file_type": "paste", "text": "x", "name": ""},
    {"file_type": "paste", "text": "x", "status": "ready"},
])
async def test_document_create_validation_errors(client, body):
    _, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers)).json()
    assert (await client.post(f"/knowledge-bases/{kb['id']}/documents", headers=headers, json=body)).status_code == 422


async def test_document_from_an_unknown_file_is_404(client):
    _, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers)).json()
    response = await client.post(f"/knowledge-bases/{kb['id']}/documents", headers=headers,
                                 json={"file_id": str(uuid.uuid4())})
    assert response.status_code == 404


async def seed_chunks(client, user_id, kb, doc_id, count):
    async with client.sessions() as db:
        scope = await open_scope(db, user_id, uuid.UUID(kb["workspace_id"]))
        repo = ChunkRepository(db, scope)
        ids = []
        for index in range(count):
            row = await repo.add(knowledge_base_id=uuid.UUID(kb["id"]), document_id=uuid.UUID(doc_id),
                                 document_name="d", text=f"chunk {index}", chunk_index=index)
            await repo.add_embedding(row.id, "hashed-128", [0.1] * 128)
            ids.append(row.id)
        await db.commit()
        return ids


async def test_deleting_a_document_cascades_to_chunks_and_recounts(client, storage_dir):
    user_id, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers)).json()
    url = f"/knowledge-bases/{kb['id']}/documents"
    file_id = (await upload(client, headers)).json()["id"]
    first = (await client.post(url, headers=headers, json={"file_id": file_id})).json()
    second = (await client.post(url, headers=headers, json={"file_type": "paste", "text": "keep me"})).json()
    gone = await seed_chunks(client, user_id, kb, first["id"], 2)
    await seed_chunks(client, user_id, kb, second["id"], 1)

    assert (await client.delete(f"/documents/{first['id']}", headers=headers)).status_code == 204
    after = (await client.get(f"/knowledge-bases/{kb['id']}", headers=headers)).json()
    assert (after["document_count"], after["chunk_count"]) == (1, 1)
    assert on_disk(storage_dir) == []
    async with client.sessions() as db:
        scope = await open_scope(db, user_id, uuid.UUID(kb["workspace_id"]))
        assert await ChunkRepository(db, scope).count() == 1
        assert await ChunkRepository(db, scope).count(Chunk.document_id == uuid.UUID(first["id"])) == 0
        for chunk_id in gone:
            assert await ChunkRepository(db, scope).get(chunk_id) is None
        assert await DocumentRepository(db, scope).count() == 1


async def test_deleting_a_knowledge_base_removes_documents_chunks_files_and_uploads(client, storage_dir):
    user_id, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers)).json()
    url = f"/knowledge-bases/{kb['id']}/documents"
    first_file = (await upload(client, headers, "a.txt")).json()["id"]
    second_file = (await upload(client, headers, "b.txt", b"other")).json()["id"]
    loose_file = (await upload(client, headers, "c.txt", b"never attached")).json()["id"]
    docs = [(await client.post(url, headers=headers, json={"file_id": f})).json() for f in (first_file, second_file)]
    await seed_chunks(client, user_id, kb, docs[0]["id"], 3)
    assert len(on_disk(storage_dir)) == 3

    assert (await client.delete(f"/knowledge-bases/{kb['id']}", headers=headers)).status_code == 204
    assert len(on_disk(storage_dir)) == 1                                           # only the never-attached file
    assert (await client.get(f"/files/{first_file}", headers=headers)).status_code == 404
    assert (await client.get(f"/files/{loose_file}", headers=headers)).status_code == 200
    async with client.sessions() as db:
        scope = await open_scope(db, user_id, uuid.UUID(kb["workspace_id"]))
        assert await KnowledgeBaseRepository(db, scope).count() == 0
        assert await DocumentRepository(db, scope).count() == 0
        assert await ChunkRepository(db, scope).count() == 0


async def test_database_rows_are_removed_even_if_the_file_is_already_gone(client, storage_dir):
    _, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers)).json()
    file_id = (await upload(client, headers)).json()["id"]
    doc = (await client.post(f"/knowledge-bases/{kb['id']}/documents", headers=headers, json={"file_id": file_id})).json()
    for path in storage_dir.iterdir():
        path.unlink()
    assert (await client.delete(f"/documents/{doc['id']}", headers=headers)).status_code == 204
    assert (await client.get(f"/knowledge-bases/{kb['id']}/documents", headers=headers)).json() == []


# ---------- isolation: a second user gets 404 on everything ----------

async def test_unauthenticated_requests_are_rejected(client):
    some = uuid.uuid4()
    calls = [
        ("GET", f"/workspaces/{some}/knowledge-bases", None), ("POST", "/knowledge-bases", {}),
        ("GET", f"/knowledge-bases/{some}", None), ("PATCH", f"/knowledge-bases/{some}", {}),
        ("DELETE", f"/knowledge-bases/{some}", None), ("GET", f"/knowledge-bases/{some}/documents", None),
        ("POST", f"/knowledge-bases/{some}/documents", {}), ("DELETE", f"/documents/{some}", None),
    ]
    for method, url, body in calls:
        assert (await client.request(method, url, json=body)).status_code == 401, (method, url)


async def test_second_user_gets_404_on_everything_and_changes_nothing(make_client, storage_dir):
    (a, a_id, ah), (b, b_id, bh) = await two_users(make_client)
    kb = (await new_kb(a, ah, name="A's KB")).json()
    file_id = (await upload(a, ah)).json()["id"]
    doc = (await a.post(f"/knowledge-bases/{kb['id']}/documents", headers=ah, json={"file_id": file_id})).json()
    paste = (await a.post(f"/knowledge-bases/{kb['id']}/documents", headers=ah,
                          json={"file_type": "paste", "text": "secret"})).json()
    spare_file = (await upload(a, ah, "spare.txt", b"spare")).json()["id"]
    b_kb = (await new_kb(b, bh, name="B's KB")).json()

    attempts = [
        await b.get(f"/workspaces/{kb['workspace_id']}/knowledge-bases", headers=bh),
        await b.post("/knowledge-bases", headers=bh, json={"workspace_id": kb["workspace_id"], "name": "intruder"}),
        await b.get(f"/knowledge-bases/{kb['id']}", headers=bh),
        await b.patch(f"/knowledge-bases/{kb['id']}", headers=bh, json={"name": "hacked"}),
        await b.delete(f"/knowledge-bases/{kb['id']}", headers=bh),
        await b.get(f"/knowledge-bases/{kb['id']}/documents", headers=bh),
        await b.post(f"/knowledge-bases/{kb['id']}/documents", headers=bh, json={"file_type": "paste", "text": "x"}),
        await b.delete(f"/documents/{doc['id']}", headers=bh),
        await b.delete(f"/documents/{paste['id']}", headers=bh),
        await b.get(f"/files/{file_id}", headers=bh),
        # B's own KB, but A's upload:
        await b.post(f"/knowledge-bases/{b_kb['id']}/documents", headers=bh, json={"file_id": spare_file}),
    ]
    assert [r.status_code for r in attempts] == [404] * len(attempts), [r.text for r in attempts]

    # nothing of A's changed, and B's lists show only B's data
    assert (await a.get(f"/knowledge-bases/{kb['id']}", headers=ah)).json()["name"] == "A's KB"
    assert len((await a.get(f"/knowledge-bases/{kb['id']}/documents", headers=ah)).json()) == 2
    assert (await a.get(f"/files/{file_id}", headers=ah)).status_code == 200
    assert len(on_disk(storage_dir)) == 2
    b_ws = await workspace_id(b, bh)
    assert [k["id"] for k in (await b.get(f"/workspaces/{b_ws}/knowledge-bases", headers=bh)).json()] == [b_kb["id"]]
    assert (await b.get(f"/knowledge-bases/{b_kb['id']}/documents", headers=bh)).json() == []
