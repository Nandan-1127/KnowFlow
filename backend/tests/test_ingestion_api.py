"""ingestion pipeline and its endpoints. 'ready' means chunked, not embedded."""

import asyncio
import uuid

from app.models import Chunk
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import INTERRUPTED_MESSAGE, DocumentRepository, fail_interrupted_documents
from app.repositories.scope import open_scope
from tests.test_extract import make_blank_pdf, make_text_pdf
from tests.test_knowledge_api import new_kb, on_disk, two_users, upload, workspace_id
from tests.test_workspaces_api import sign_up

SCANNED = "No text layer found (scanned PDF). OCR is not supported yet."
NAMES = ["Indexing", "Retrieval", "Ranking", "Generation", "Evaluation", "Caching", "Safety", "Costs"]
TEXT = "\n\n".join(
    f"{NAMES[i - 1]} notes:\n\nRetrieval augmented generation finds passages first. It then answers from them. "
    f"Paragraph {i} adds more words so that several chunks are produced from this small file." for i in range(1, 9)
)


def uid(value):
    return value if isinstance(value, uuid.UUID) else uuid.UUID(value)


async def wait_done(client, headers, kb_id, doc_id):
    for _ in range(100):
        docs = (await client.get(f"/knowledge-bases/{kb_id}/documents", headers=headers)).json()
        doc = next(d for d in docs if d["id"] == doc_id)
        if doc["status"] not in ("queued", "processing"):
            return doc
        await asyncio.sleep(0.05)
    raise AssertionError("document never finished")


async def make_doc(client, headers, kb_id, file_name, data, ctype):
    file_id = (await upload(client, headers, file_name, data, ctype)).json()["id"]
    created = await client.post(f"/knowledge-bases/{kb_id}/documents", headers=headers, json={"file_id": file_id})
    assert created.status_code == 201 and created.json()["status"] == "queued"
    return file_id, created.json()["id"]


async def db_chunks(client, user_id, headers, doc_id):
    ws = uuid.UUID(await workspace_id(client, headers))
    async with client.sessions() as s:
        return await ChunkRepository(s, await open_scope(s, uid(user_id), ws)).count(Chunk.document_id == uuid.UUID(doc_id))


async def test_upload_process_chunks_preview_reprocess_delete(client, storage_dir):
    user_id, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers, chunking_strategy="recursive", chunk_size=300, chunk_overlap=30)).json()
    file_id, doc_id = await make_doc(client, headers, kb["id"], "guide.txt", TEXT.encode(), "text/plain")

    doc = await wait_done(client, headers, kb["id"], doc_id)
    assert doc["status"] == "ready" and doc["error"] == "" and doc["chunk_count"] > 3  # the default model is embedded too since 7b (FAKE encoder in tests)
    assert doc["char_count"] == len(TEXT) and doc["page_count"] == 1 and doc["processing_ms"] is not None
    assert doc["chunking_strategy"] == "recursive" and doc["embedding_model"] == "hashed-128"  # chunked and embedded
    kb_now = (await client.get(f"/knowledge-bases/{kb['id']}", headers=headers)).json()
    assert kb_now["status"] == "ready" and kb_now["chunk_count"] == doc["chunk_count"] and kb_now["last_indexed_at"]

    page = (await client.get(f"/knowledge-bases/{kb['id']}/chunks", headers=headers, params={"document_id": doc_id})).json()
    assert page["total"] == doc["chunk_count"] and len(page["items"]) == min(50, page["total"])
    assert [c["chunk_index"] for c in page["items"]] == sorted(c["chunk_index"] for c in page["items"])
    assert page["items"][0]["document_name"] == "guide.txt" and page["items"][0]["page"] == 1
    assert "embedding" not in page["items"][0]
    small = (await client.get(f"/knowledge-bases/{kb['id']}/chunks", headers=headers, params={"limit": 2, "offset": 1})).json()
    assert len(small["items"]) == 2 and small["items"][0]["id"] == page["items"][1]["id"]
    assert (await client.get(f"/knowledge-bases/{kb['id']}/chunks", headers=headers, params={"limit": 0})).status_code == 422
    unknown = await client.get(f"/knowledge-bases/{kb['id']}/chunks", headers=headers, params={"document_id": str(uuid.uuid4())})
    assert unknown.status_code == 404

    preview = await client.post(f"/documents/{doc_id}/chunk-preview", headers=headers, json={"chunking_strategy": "structure"})
    assert preview.status_code == 200
    body = preview.json()
    assert body["chunking_strategy"] == "structure" and body["chunk_size"] == 300 and body["stats"]["sections"] >= 8
    assert body["chunks"][0]["section"] and body["total_before_cap"] == len(body["chunks"])
    assert await db_chunks(client, user_id, headers, doc_id) == doc["chunk_count"]  # nothing saved
    bad = await client.post(f"/documents/{doc_id}/chunk-preview", headers=headers, json={"chunk_size": 200, "chunk_overlap": 200})
    assert bad.status_code == 422

    old_ids = {c["id"] for c in page["items"]}
    again = await client.post(f"/documents/{doc_id}/reprocess", headers=headers)
    assert again.status_code == 202 and again.json()["status"] == "queued" and again.json()["chunk_count"] == 0
    redone = await wait_done(client, headers, kb["id"], doc_id)
    assert redone["status"] == "ready" and redone["chunk_count"] == doc["chunk_count"]
    new_page = (await client.get(f"/knowledge-bases/{kb['id']}/chunks", headers=headers, params={"document_id": doc_id})).json()
    assert not old_ids & {c["id"] for c in new_page["items"]}  # old chunks were replaced, not kept

    assert (await client.delete(f"/documents/{doc_id}", headers=headers)).status_code == 204
    assert await db_chunks(client, user_id, headers, doc_id) == 0 and on_disk(storage_dir) == []
    kb_end = (await client.get(f"/knowledge-bases/{kb['id']}", headers=headers)).json()
    assert kb_end["chunk_count"] == 0 and kb_end["document_count"] == 0


async def test_scanned_pdf_ends_failed_with_the_clear_message(client):
    user_id, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers)).json()
    _, doc_id = await make_doc(client, headers, kb["id"], "scan.pdf", make_blank_pdf(), "application/pdf")
    doc = await wait_done(client, headers, kb["id"], doc_id)
    assert doc["status"] == "failed" and doc["error"] == SCANNED and doc["chunk_count"] == 0
    assert (await client.get(f"/knowledge-bases/{kb['id']}", headers=headers)).json()["status"] == "empty"
    preview = await client.post(f"/documents/{doc_id}/chunk-preview", headers=headers, json={})
    assert preview.status_code == 422 and preview.json()["detail"] == SCANNED
    # reprocess runs again and fails the same way (it is allowed once the first run ended)
    assert (await client.post(f"/documents/{doc_id}/reprocess", headers=headers)).status_code == 202
    assert (await wait_done(client, headers, kb["id"], doc_id))["error"] == SCANNED


async def test_text_pdf_pages_and_pasted_text(client):
    _, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers)).json()
    pdf = make_text_pdf(["First page has enough words in it.", "Second page also has enough words."])
    _, pdf_id = await make_doc(client, headers, kb["id"], "two.pdf", pdf, "application/pdf")
    doc = await wait_done(client, headers, kb["id"], pdf_id)
    assert doc["status"] == "ready" and doc["page_count"] == 2
    pages = (await client.get(f"/knowledge-bases/{kb['id']}/chunks", headers=headers)).json()["items"]
    assert sorted({c["page"] for c in pages}) == [1, 2]

    short = (await client.post(f"/knowledge-bases/{kb['id']}/documents", headers=headers,
                               json={"file_type": "paste", "text": "too short"})).json()
    done = await wait_done(client, headers, kb["id"], short["id"])
    assert done["status"] == "failed" and done["error"] == "No readable text found in this file."
    ok = (await client.post(f"/knowledge-bases/{kb['id']}/documents", headers=headers,
                            json={"file_type": "paste", "text": TEXT})).json()
    assert (await wait_done(client, headers, kb["id"], ok["id"]))["status"] == "ready"


async def test_300_chunk_cap_is_reported_as_a_warning(client):
    _, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers, chunking_strategy="fixed", chunk_size=200, chunk_overlap=0)).json()
    created = (await client.post(f"/knowledge-bases/{kb['id']}/documents", headers=headers,
                                 json={"file_type": "paste", "text": "word. " * 12000})).json()
    doc = await wait_done(client, headers, kb["id"], created["id"])
    assert doc["status"] == "ready" and doc["chunk_count"] == 300
    assert doc["error"].startswith("Warning: only the first 300 of 360 chunks were kept")
    preview = (await client.post(f"/documents/{created['id']}/chunk-preview", headers=headers, json={})).json()
    assert preview["total_before_cap"] == 360 and preview["dropped_by_cap"] == 60 and len(preview["chunks"]) == 300


async def test_reprocess_is_refused_while_processing(client):
    user_id, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers)).json()
    created = (await client.post(f"/knowledge-bases/{kb['id']}/documents", headers=headers,
                                 json={"file_type": "paste", "text": TEXT})).json()
    await wait_done(client, headers, kb["id"], created["id"])
    ws = uuid.UUID(await workspace_id(client, headers))
    async with client.sessions() as s:
        scope = await open_scope(s, uid(user_id), ws)
        await DocumentRepository(s, scope).update(uuid.UUID(created["id"]), status="processing")
        await s.commit()
    assert (await client.post(f"/documents/{created['id']}/reprocess", headers=headers)).status_code == 409


async def test_startup_marks_stuck_processing_documents_failed(client):
    user_id, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers)).json()
    ws = uuid.UUID(await workspace_id(client, headers))
    async with client.sessions() as s:
        scope = await open_scope(s, uid(user_id), ws)
        repo = DocumentRepository(s, scope)
        stuck = await repo.add(knowledge_base_id=uuid.UUID(kb["id"]), name="a", file_type="paste", status="processing")
        queued = await repo.add(knowledge_base_id=uuid.UUID(kb["id"]), name="b", file_type="paste", status="queued")
        await s.commit()
        assert await fail_interrupted_documents(s) >= 1
        assert (await repo.get(stuck.id)).status == "failed" and (await repo.get(stuck.id)).error == INTERRUPTED_MESSAGE
        assert (await repo.get(queued.id)).status == "queued"


async def test_second_user_gets_404_on_every_new_endpoint(make_client):
    (a, _, a_headers), (b, b_id, b_headers) = await two_users(make_client)
    kb = (await new_kb(a, a_headers)).json()
    created = (await a.post(f"/knowledge-bases/{kb['id']}/documents", headers=a_headers,
                            json={"file_type": "paste", "text": TEXT})).json()
    doc = await wait_done(a, a_headers, kb["id"], created["id"])
    chunk_id = (await a.get(f"/knowledge-bases/{kb['id']}/chunks", headers=a_headers)).json()["items"][0]["id"]
    assert (await b.get(f"/knowledge-bases/{kb['id']}/chunks", headers=b_headers)).status_code == 404
    assert (await b.post(f"/documents/{doc['id']}/chunk-preview", headers=b_headers, json={})).status_code == 404
    assert (await b.post(f"/documents/{doc['id']}/reprocess", headers=b_headers)).status_code == 404
    b_kb = (await new_kb(b, b_headers)).json()
    cross = await b.get(f"/knowledge-bases/{b_kb['id']}/chunks", headers=b_headers, params={"document_id": doc["id"]})
    assert cross.status_code == 404
    assert (await b.get(f"/knowledge-bases/{b_kb['id']}/chunks", headers=b_headers)).json()["total"] == 0
    still = await wait_done(a, a_headers, kb["id"], doc["id"])
    assert still["status"] == "ready" and still["chunk_count"] == doc["chunk_count"] and chunk_id
