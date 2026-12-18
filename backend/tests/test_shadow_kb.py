"""shadow knowledge bases (hidden chunking/embedding variants). User B must never see user A's shadows."""

import uuid
from datetime import timedelta

import pytest

from app.models import Document
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.repositories.experiments import ExperimentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.scope import NotInWorkspace, open_scope
from app.services.storage import get_storage
from app.services.studio.shadow import (
    MAX_SHADOW_DOCUMENTS,
    ShadowError,
    cleanup_unused_shadows,
    ensure_variant_kb,
    variant_status,
    wait_for_variant,
)
from tests.test_ingestion_api import TEXT, make_doc, wait_done
from tests.test_knowledge_api import new_kb, on_disk, two_users, workspace_id
from tests.test_workspaces_api import sign_up

PARENT = dict(chunking_strategy="recursive", chunk_size=300, chunk_overlap=30, embedding_model="hashed-128")
FIXED = dict(chunking_strategy="fixed", chunk_size=200, chunk_overlap=0, embedding_model="hashed-128")


async def setup_parent(client, headers, paste=True):
    kb = (await new_kb(client, headers, **PARENT)).json()
    _, doc_id = await make_doc(client, headers, kb["id"], "guide.txt", TEXT.encode(), "text/plain")
    assert (await wait_done(client, headers, kb["id"], doc_id))["status"] == "ready"
    if paste:
        pasted = await client.post(f"/knowledge-bases/{kb['id']}/documents", headers=headers,
                                   json={"file_type": "paste", "name": "pasted", "text": "Pasted notes about shadows. " * 40})
        assert (await wait_done(client, headers, kb["id"], pasted.json()["id"]))["status"] == "ready"
    return kb


async def chunks_of(client, headers, kb_id):
    page = (await client.get(f"/knowledge-bases/{kb_id}/chunks", headers=headers, params={"limit": 200})).json()
    return page["items"], page["total"]


class Jobs:
    """Stands in for BackgroundTasks. The tests share ONE database connection, so a build must not overlap other
    queries: the test runs the queued build itself, then checks the state (status polling is covered at the end)."""

    def __init__(self):
        self.queued = []

    def add_task(self, fn, *args):
        self.queued.append((fn, args))


async def variant(client, user_id, headers, parent_id, **settings):
    ws = uuid.UUID(await workspace_id(client, headers))
    jobs = Jobs()
    async with client.sessions() as db:
        scope = await open_scope(db, user_id, ws)
        made = await ensure_variant_kb(db, scope, user_id, client.sessions, get_storage(), uuid.UUID(parent_id),
                                       background=jobs, **settings)
    for fn, args in jobs.queued:
        await fn(*args)
    if made.created:
        assert len(jobs.queued) == 1
        async with client.sessions() as db:
            state = await variant_status(db, await open_scope(db, user_id, ws), made.kb.id)
        assert state["status"] == "ready" and state["failed"] == 0, state
    else:
        assert jobs.queued == []
    return made


async def shadows_of(client, user_id, headers, parent_id):
    ws = uuid.UUID(await workspace_id(client, headers))
    async with client.sessions() as db:
        scope = await open_scope(db, user_id, ws)
        from app.models import KnowledgeBase
        return await KnowledgeBaseRepository(db, scope).list(KnowledgeBase.parent_kb_id == uuid.UUID(parent_id))


async def test_variant_has_different_chunks_and_parent_is_untouched(client, storage_dir):
    user_id, headers = await sign_up(client, "a@example.com")
    parent = await setup_parent(client, headers)
    before, total_before = await chunks_of(client, headers, parent["id"])
    files_before = on_disk(storage_dir)

    made = await variant(client, user_id, headers, parent["id"], **FIXED)
    assert made.created and made.kb.is_shadow and str(made.kb.parent_kb_id) == parent["id"]
    shadow = (await client.get(f"/knowledge-bases/{made.kb.id}", headers=headers)).json()
    assert shadow["is_shadow"] and shadow["chunking_strategy"] == "fixed" and shadow["document_count"] == 2
    assert shadow["status"] == "ready" and shadow["chunk_count"] > 0

    items, total = await chunks_of(client, headers, str(made.kb.id))
    assert total != total_before and {c["chunking_strategy"] for c in items} == {"fixed"}
    assert {c["document_name"] for c in items} == {"guide.txt", "pasted"}
    assert {c["id"] for c in items}.isdisjoint({c["id"] for c in before})
    after, total_after = await chunks_of(client, headers, parent["id"])
    assert [c["id"] for c in after] == [c["id"] for c in before] and total_after == total_before  # parent untouched
    assert (await client.get(f"/knowledge-bases/{parent['id']}", headers=headers)).json()["chunk_count"] == total_before

    # the shadow's file is its own copy: the unique storage_key index holds, and the parent's file stays when the shadow goes
    ws = uuid.UUID(await workspace_id(client, headers))
    async with client.sessions() as db:
        scope = await open_scope(db, user_id, ws)
        docs = await DocumentRepository(db, scope).list(Document.knowledge_base_id.in_([made.kb.id, uuid.UUID(parent["id"])]))
    keys = [d.storage_key for d in docs if d.storage_key]
    assert len(keys) == 2 and len(set(keys)) == 2 and len(on_disk(storage_dir)) == len(files_before) + 1
    assert (await client.delete(f"/knowledge-bases/{made.kb.id}", headers=headers)).status_code == 204
    assert on_disk(storage_dir) == files_before


async def test_default_background_path_and_status_polling(client, storage_dir):
    import asyncio

    from app.services.studio import shadow as shadow_module

    user_id, headers = await sign_up(client, "a@example.com")
    parent = await setup_parent(client, headers)
    ws = uuid.UUID(await workspace_id(client, headers))
    async with client.sessions() as db:
        scope = await open_scope(db, user_id, ws)
        made = await ensure_variant_kb(db, scope, user_id, client.sessions, get_storage(), uuid.UUID(parent["id"]), **FIXED)
    assert made.created
    await asyncio.gather(*shadow_module._tasks)  # no BackgroundTasks given: the build ran as an asyncio task
    state = await wait_for_variant(client.sessions, user_id, ws, made.kb.id, timeout_s=5, interval_s=0.05)
    assert state["status"] == "ready" and state["documents"] == 2 and state["ready"] == 2 and state["chunk_count"] > 0


async def test_chunk_cap_applies_to_a_shadow_document(client, storage_dir):
    user_id, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers, **PARENT)).json()
    big = await client.post(f"/knowledge-bases/{kb['id']}/documents", headers=headers,
                            json={"file_type": "paste", "name": "big", "text": " ".join(f"word{i}" for i in range(30000))})
    assert (await wait_done(client, headers, kb["id"], big.json()["id"]))["status"] == "ready"
    made = await variant(client, user_id, headers, kb["id"], **{**FIXED, "chunk_size": 200})
    _, total = await chunks_of(client, headers, str(made.kb.id))
    assert total == 300  # capped per document, not unbounded
    docs = (await client.get(f"/knowledge-bases/{made.kb.id}/documents", headers=headers)).json()
    assert "300" in docs[0]["error"]  # the pipeline's warning is kept


async def test_same_request_reuses_the_shadow(client, storage_dir):
    user_id, headers = await sign_up(client, "a@example.com")
    parent = await setup_parent(client, headers)
    first = await variant(client, user_id, headers, parent["id"], **FIXED)
    files = on_disk(storage_dir)
    second = await variant(client, user_id, headers, parent["id"], **FIXED)
    assert not second.created and second.kb.id == first.kb.id and on_disk(storage_dir) == files
    other = await variant(client, user_id, headers, parent["id"], **{**FIXED, "chunk_size": 400})
    assert other.created and other.kb.id != first.kb.id
    assert len(await shadows_of(client, user_id, headers, parent["id"])) == 2
    same_as_parent = await variant(client, user_id, headers, parent["id"], **PARENT)
    assert not same_as_parent.created and same_as_parent.kb.id == uuid.UUID(parent["id"])  # no copy needed

    # the parent gains a document: the old shadow no longer matches, so a new one is built
    await client.post(f"/knowledge-bases/{parent['id']}/documents", headers=headers, json={"file_type": "paste", "name": "late", "text": "More notes. " * 60})
    for _ in range(100):
        docs = (await client.get(f"/knowledge-bases/{parent['id']}/documents", headers=headers)).json()
        if all(d["status"] == "ready" for d in docs):
            break
    third = await variant(client, user_id, headers, parent["id"], **FIXED)
    assert third.created and third.kb.id != first.kb.id


async def test_bad_variants_are_refused(client, storage_dir):
    user_id, headers = await sign_up(client, "a@example.com")
    parent = await setup_parent(client, headers, paste=False)
    for bad in ({**FIXED, "chunking_strategy": "magic"}, {**FIXED, "chunk_overlap": 300, "chunk_size": 300},
                {**FIXED, "embedding_model": "gpt"}, {**FIXED, "chunk_size": 50}):
        with pytest.raises(ShadowError):
            await variant(client, user_id, headers, parent["id"], **bad)
    empty = (await new_kb(client, headers, **PARENT)).json()
    with pytest.raises(ShadowError, match="no ready documents"):
        await variant(client, user_id, headers, empty["id"], **FIXED)
    assert MAX_SHADOW_DOCUMENTS == 20
    made = await variant(client, user_id, headers, parent["id"], **FIXED)
    with pytest.raises(ShadowError, match="another variant"):
        await variant(client, user_id, headers, str(made.kb.id), **{**FIXED, "chunk_size": 500})
    assert len(await shadows_of(client, user_id, headers, parent["id"])) == 1  # failed attempts left nothing behind


async def test_shadows_are_hidden_from_lists_and_counts_and_cannot_be_edited(client, storage_dir):
    user_id, headers = await sign_up(client, "a@example.com")
    parent = await setup_parent(client, headers)
    made = await variant(client, user_id, headers, parent["id"], **FIXED)
    ws = await workspace_id(client, headers)
    listed = (await client.get(f"/workspaces/{ws}/knowledge-bases", headers=headers)).json()
    assert [k["id"] for k in listed] == [parent["id"]] and all(not k["is_shadow"] for k in listed)
    async with client.sessions() as db:
        repo = KnowledgeBaseRepository(db, await open_scope(db, user_id, uuid.UUID(ws)))
        assert await repo.count_visible() == 1 and await repo.count() == 2
        assert [k.id for k in await repo.list_visible()] == [uuid.UUID(parent["id"])]
    patched = await client.patch(f"/knowledge-bases/{made.kb.id}", headers=headers, json={"chunk_size": 500})
    assert patched.status_code == 409


async def test_deleting_the_parent_deletes_its_shadows(client, storage_dir):
    user_id, headers = await sign_up(client, "a@example.com")
    parent = await setup_parent(client, headers)
    a = await variant(client, user_id, headers, parent["id"], **FIXED)
    b = await variant(client, user_id, headers, parent["id"], **{**FIXED, "chunk_size": 400})
    assert len(on_disk(storage_dir)) == 3  # parent's file + one copy per shadow
    assert (await client.delete(f"/knowledge-bases/{parent['id']}", headers=headers)).status_code == 204
    for made in (a, b):
        assert (await client.get(f"/knowledge-bases/{made.kb.id}", headers=headers)).status_code == 404
    assert on_disk(storage_dir) == []
    ws = uuid.UUID(await workspace_id(client, headers))
    async with client.sessions() as db:
        scope = await open_scope(db, user_id, ws)
        assert await ChunkRepository(db, scope).count() == 0 and await DocumentRepository(db, scope).count() == 0


async def test_cleanup_removes_only_unused_old_shadows(client, storage_dir):
    user_id, headers = await sign_up(client, "a@example.com")
    parent = await setup_parent(client, headers)
    unused = await variant(client, user_id, headers, parent["id"], **FIXED)
    used = await variant(client, user_id, headers, parent["id"], **{**FIXED, "chunk_size": 400})
    ws = uuid.UUID(await workspace_id(client, headers))
    async with client.sessions() as db:
        scope = await open_scope(db, user_id, ws)
        await ExperimentRepository(db, scope).add(
            knowledge_base_id=uuid.UUID(parent["id"]), query="q", configs=[{}], results=[{"shadow_kb_id": str(used.kb.id)}])
        await db.commit()
        assert await cleanup_unused_shadows(db, scope, get_storage()) == []  # too young: inside the grace period
        removed = await cleanup_unused_shadows(db, scope, get_storage(), older_than=timedelta(0))
    assert removed == [unused.kb.id]
    assert (await client.get(f"/knowledge-bases/{unused.kb.id}", headers=headers)).status_code == 404
    assert (await client.get(f"/knowledge-bases/{used.kb.id}", headers=headers)).status_code == 200
    assert len(on_disk(storage_dir)) == 2  # parent's file + the kept shadow's copy
    assert (await client.get(f"/knowledge-bases/{parent['id']}", headers=headers)).status_code == 200


async def test_another_user_gets_404(make_client, storage_dir):
    (a, a_id, a_headers), (b, b_id, b_headers) = await two_users(make_client)
    parent = await setup_parent(a, a_headers)
    made = await variant(a, a_id, a_headers, parent["id"], **FIXED)
    ws_a = await workspace_id(a, a_headers)
    ws_b = uuid.UUID(await workspace_id(b, b_headers))
    assert (await b.get(f"/knowledge-bases/{made.kb.id}", headers=b_headers)).status_code == 404
    assert (await b.get(f"/knowledge-bases/{made.kb.id}/chunks", headers=b_headers)).status_code == 404
    assert (await b.delete(f"/knowledge-bases/{made.kb.id}", headers=b_headers)).status_code == 404
    assert (await b.get(f"/workspaces/{ws_a}/knowledge-bases", headers=b_headers)).status_code == 404
    async with b.sessions() as db:
        scope_b = await open_scope(db, b_id, ws_b)
        with pytest.raises(NotInWorkspace):  # B's scope cannot reach A's parent, nor build from it
            await ensure_variant_kb(db, scope_b, b_id, b.sessions, get_storage(), uuid.UUID(parent["id"]), **FIXED)
        with pytest.raises(NotInWorkspace):
            await variant_status(db, scope_b, made.kb.id)
        assert await cleanup_unused_shadows(db, scope_b, get_storage(), older_than=timedelta(0)) == []
    assert (await a.get(f"/knowledge-bases/{made.kb.id}", headers=a_headers)).status_code == 200  # untouched
