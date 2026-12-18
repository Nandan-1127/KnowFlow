"""embeddings in ingestion, switching a KB's model, query embedding in retrieval.
FakeEncoder only (FAKE vectors: these tests check plumbing and storage, not embedding quality); no ML packages."""

import asyncio
import uuid

import pytest
from sqlalchemy import text

from app.repositories.knowledge import reset_interrupted_embedding_jobs
from app.repositories.scope import open_scope
from app.services.rag import embeddings
from app.services.rag.embeddings import INSTALL_HELP, MissingMLPackage, ModelLoadError
from app.services.rag.retrieval import retrieve
from tests.fakes import FakeEncoder
from tests.test_ingestion_api import TEXT, make_doc, uid, wait_done
from tests.test_knowledge_api import new_kb, workspace_id
from tests.test_workspaces_api import sign_up

BGE_PREFIX = "Represent this sentence for searching relevant passages: "
SMALL = dict(chunking_strategy="recursive", chunk_size=300, chunk_overlap=30)
MANY = "\n\n".join(f"Section {i}:\n\nRetrieval augmented generation finds passages first. Paragraph {i} adds words." for i in range(1, 61))


class Recorder:
    """Factory that hands out FakeEncoders and remembers them by model id (for the texts each one was asked to encode)."""

    def __init__(self):
        self.by_model: dict[str, list[FakeEncoder]] = {}

    def __call__(self, spec):
        enc = FakeEncoder(spec.dims)
        self.by_model.setdefault(spec.id, []).append(enc)
        return enc

    def texts(self, model):
        return [t for enc in self.by_model.get(model, []) for call in enc.calls for t in call]

    def batches(self, model):
        return [len(call) for enc in self.by_model.get(model, []) for call in enc.calls]


@pytest.fixture
def rec():
    recorder = Recorder()
    embeddings.set_encoder_factory(recorder)  # the autouse fixture restores the default afterwards
    return recorder


async def ingest(client, headers, kb_id, data=TEXT, name="g.txt"):
    _, doc_id = await make_doc(client, headers, kb_id, name, data.encode(), "text/plain")
    return doc_id, await wait_done(client, headers, kb_id, doc_id)


async def sql(client, query, **params):
    async with client.sessions() as s:
        return (await s.execute(text(query), params)).all()


async def count(client, where="true", **params):
    return (await sql(client, f"SELECT count(*) FROM chunk_embeddings e JOIN chunks c ON c.id = e.chunk_id WHERE {where}", **params))[0][0]


async def wait_idle(client, headers, kb_id):
    for _ in range(100):
        kb = (await client.get(f"/knowledge-bases/{kb_id}", headers=headers)).json()
        if not kb["embedding_target"]:
            return kb
        await asyncio.sleep(0.05)
    raise AssertionError("embedding job did not finish")


@pytest.mark.parametrize("model,dims", [("hashed-128", 128), ("semantic-minilm", 384), ("semantic-bge", 384)])
async def test_ingestion_stores_one_row_per_chunk_for_the_kb_model(client, rec, model, dims):
    _, headers = await sign_up(client, f"{model}@example.com")
    kb = (await new_kb(client, headers, embedding_model=model, **SMALL)).json()
    _, doc = await ingest(client, headers, kb["id"])
    assert doc["status"] == "ready" and doc["error"] == "" and doc["embedding_model"] == model and doc["chunk_count"] > 3
    rows = await sql(client, "SELECT model, dims, count(*) FROM chunk_embeddings GROUP BY model, dims")
    assert [tuple(r) for r in rows] == [(model, dims, doc["chunk_count"])]
    # the stored vector is the registry's vector for that chunk text (float32 storage)
    chunk = (await sql(client, "SELECT c.id, c.text, e.embedding::text FROM chunks c JOIN chunk_embeddings e ON e.chunk_id = c.id LIMIT 1"))[0]
    stored = [float(x) for x in chunk[2].strip("[]").split(",")]
    expected = embeddings.embed_documents(model, [chunk[1]], registry=embeddings.get_registry()).vectors[0]
    assert len(stored) == 384 and stored == pytest.approx(expected, abs=1e-5)
    assert all(x == 0.0 for x in stored[dims:])
    if model == "semantic-bge":
        assert not any(t.startswith(BGE_PREFIX) for t in rec.texts(model))  # documents are never prefixed


async def test_ingestion_embeds_in_batches_of_16(client, rec):
    _, headers = await sign_up(client, "batch@example.com")
    kb = (await new_kb(client, headers, embedding_model="semantic-minilm", **SMALL)).json()
    _, doc = await ingest(client, headers, kb["id"], MANY)
    assert doc["status"] == "ready" and doc["chunk_count"] > 16
    sizes = [s for s in rec.batches("semantic-minilm")]
    assert max(sizes) == 16 and sum(sizes) >= doc["chunk_count"] and sizes[0] == 16


async def test_a_model_that_cannot_load_fails_the_document_with_the_install_hint(client):
    def broken(spec):
        raise MissingMLPackage(INSTALL_HELP)

    embeddings.set_encoder_factory(broken)
    _, headers = await sign_up(client, "broken@example.com")
    kb = (await new_kb(client, headers, embedding_model="semantic-minilm", **SMALL)).json()
    _, doc = await ingest(client, headers, kb["id"])
    assert doc["status"] == "failed" and doc["chunk_count"] == 0
    assert 'pip install -e ".[ml]"' in doc["error"] and "download.pytorch.org/whl/cpu" in doc["error"]
    assert await count(client) == 0 and (await sql(client, "SELECT count(*) FROM chunks"))[0][0] == 0
    # the heuristic model needs no package and still works in the same KB setup
    hashed = (await new_kb(client, headers, embedding_model="hashed-128", **SMALL)).json()
    assert (await ingest(client, headers, hashed["id"]))[1]["status"] == "ready"


async def test_adding_a_second_model_keeps_chunks_and_old_rows(client, rec):
    _, headers = await sign_up(client, "switch@example.com")
    kb = (await new_kb(client, headers, embedding_model="semantic-minilm", **SMALL)).json()
    doc_id, doc = await ingest(client, headers, kb["id"])
    chunks_before = await sql(client, "SELECT id, text, chunk_index FROM chunks ORDER BY id")
    old_rows = await sql(client, "SELECT chunk_id, dims, embedding::text FROM chunk_embeddings WHERE model = 'semantic-minilm' ORDER BY chunk_id")
    assert len(old_rows) == doc["chunk_count"]

    started = await client.post(f"/knowledge-bases/{kb['id']}/embeddings", headers=headers, json={"model": "semantic-bge"})
    assert started.status_code == 202 and started.json()["embedding_target"] == "semantic-bge"
    now = await wait_idle(client, headers, kb["id"])
    assert now["embedding_model"] == "semantic-bge" and now["embedding_error"] is None  # the active model switched

    assert await sql(client, "SELECT id, text, chunk_index FROM chunks ORDER BY id") == chunks_before  # chunks untouched
    assert await sql(client, "SELECT chunk_id, dims, embedding::text FROM chunk_embeddings WHERE model = 'semantic-minilm' ORDER BY chunk_id") == old_rows
    per_model = {r[0]: r[1] for r in await sql(client, "SELECT model, count(*) FROM chunk_embeddings GROUP BY model")}
    assert per_model == {"semantic-minilm": doc["chunk_count"], "semantic-bge": doc["chunk_count"]}
    assert not any(t.startswith(BGE_PREFIX) for t in rec.texts("semantic-bge"))  # re-embedding sends documents, no prefix
    doc_after = next(d for d in (await client.get(f"/knowledge-bases/{kb['id']}/documents", headers=headers)).json() if d["id"] == doc_id)
    assert doc_after["status"] == "ready" and doc_after["chunk_count"] == doc["chunk_count"]

    # running it again changes nothing (idempotent): nothing is missing
    assert (await client.post(f"/knowledge-bases/{kb['id']}/embeddings", headers=headers, json={"model": "semantic-bge"})).status_code == 202
    await wait_idle(client, headers, kb["id"])
    assert await count(client) == 2 * doc["chunk_count"]


async def test_dense_retrieval_uses_the_active_model(client, rec):
    user_id, headers = await sign_up(client, "dense@example.com")
    kb = (await new_kb(client, headers, embedding_model="semantic-minilm", **SMALL)).json()
    await ingest(client, headers, kb["id"])
    ws = uuid.UUID(await workspace_id(client, headers))
    chunk_text = (await sql(client, "SELECT text FROM chunks ORDER BY chunk_index LIMIT 1"))[0][0]
    kb_id = uid(kb["id"])

    async def dense(query):
        async with client.sessions() as s:
            return await retrieve(s, await open_scope(s, user_id, ws), kb_id, query, "dense", 3)

    before = await dense(chunk_text)  # FAKE vectors: identical text gives an identical vector, so the same chunk comes first
    assert before[0].text == chunk_text and before[0].dense_score == pytest.approx(1.0, abs=1e-4)
    assert rec.by_model["semantic-minilm"][-1].calls[-1] == [chunk_text]  # query sent to the active model, no prefix

    await client.post(f"/knowledge-bases/{kb['id']}/embeddings", headers=headers, json={"model": "semantic-bge"})
    await wait_idle(client, headers, kb["id"])
    after = await dense(chunk_text)
    assert rec.by_model["semantic-bge"][-1].calls[-1] == [BGE_PREFIX + chunk_text]  # now the bge model, query prefix applied
    assert after and after[0].dense_score < 0.9  # the prefix changes the FAKE vector, so it is no longer an exact match
    hybrid = await retrieve_hybrid(client, user_id, ws, kb_id, "retrieval augmented generation")
    assert hybrid and all(r.document_name == "g.txt" for r in hybrid)


async def retrieve_hybrid(client, user_id, ws, kb_id, query):
    async with client.sessions() as s:
        return await retrieve(s, await open_scope(s, user_id, ws), kb_id, query, "hybrid", 3)


async def test_another_user_gets_404_and_nothing_changes(client, rec):
    _, owner = await sign_up(client, "owner@example.com")
    _, other = await sign_up(client, "other@example.com")
    kb = (await new_kb(client, owner, embedding_model="semantic-minilm", **SMALL)).json()
    await ingest(client, owner, kb["id"])
    r = await client.post(f"/knowledge-bases/{kb['id']}/embeddings", headers=other, json={"model": "semantic-bge"})
    assert r.status_code == 404
    assert (await client.post(f"/knowledge-bases/{uuid.uuid4()}/embeddings", headers=owner, json={"model": "semantic-bge"})).status_code == 404
    kb_now = (await client.get(f"/knowledge-bases/{kb['id']}", headers=owner)).json()
    assert kb_now["embedding_model"] == "semantic-minilm" and kb_now["embedding_target"] is None
    assert {r[0] for r in await sql(client, "SELECT model FROM chunk_embeddings")} == {"semantic-minilm"}


async def test_cascade_removes_every_models_rows(client, rec):
    _, headers = await sign_up(client, "cascade@example.com")
    kb = (await new_kb(client, headers, embedding_model="semantic-minilm", **SMALL)).json()
    doc_id, doc = await ingest(client, headers, kb["id"])
    await client.post(f"/knowledge-bases/{kb['id']}/embeddings", headers=headers, json={"model": "semantic-bge"})
    await wait_idle(client, headers, kb["id"])
    await client.post(f"/knowledge-bases/{kb['id']}/embeddings", headers=headers, json={"model": "hashed-128"})
    await wait_idle(client, headers, kb["id"])
    assert await count(client) == 3 * doc["chunk_count"]
    assert (await client.post(f"/documents/{doc_id}/reprocess", headers=headers)).status_code == 202
    again = await wait_done(client, headers, kb["id"], doc_id)  # reprocess replaces chunks: the old rows of ALL models go
    assert await count(client) == again["chunk_count"]  # only the KB's active model (hashed-128) is re-embedded
    assert {r[0] for r in await sql(client, "SELECT model FROM chunk_embeddings")} == {"hashed-128"}
    assert (await client.delete(f"/knowledge-bases/{kb['id']}", headers=headers)).status_code == 204
    assert await count(client) == 0


async def test_a_failing_job_reports_why_and_changes_nothing_else(client):
    _, headers = await sign_up(client, "jobfail@example.com")
    kb = (await new_kb(client, headers, embedding_model="hashed-128", **SMALL)).json()
    _, doc = await ingest(client, headers, kb["id"])

    def broken(spec):
        raise ModelLoadError("could not load " + INSTALL_HELP)

    embeddings.set_encoder_factory(broken)
    assert (await client.post(f"/knowledge-bases/{kb['id']}/embeddings", headers=headers, json={"model": "semantic-bge"})).status_code == 202
    now = await wait_idle(client, headers, kb["id"])
    assert now["embedding_model"] == "hashed-128" and 'pip install -e ".[ml]"' in now["embedding_error"]
    assert await count(client) == doc["chunk_count"]  # only the old model's rows exist
    # a later successful run clears the error
    embeddings.set_encoder_factory(lambda spec: FakeEncoder(spec.dims))
    await client.post(f"/knowledge-bases/{kb['id']}/embeddings", headers=headers, json={"model": "semantic-bge"})
    ok = await wait_idle(client, headers, kb["id"])
    assert ok["embedding_model"] == "semantic-bge" and ok["embedding_error"] is None


async def test_start_rules_and_restart_recovery(client, rec):
    _, headers = await sign_up(client, "rules@example.com")
    kb = (await new_kb(client, headers, embedding_model="hashed-128", **SMALL)).json()
    await ingest(client, headers, kb["id"])
    assert (await client.post(f"/knowledge-bases/{kb['id']}/embeddings", headers=headers, json={"model": "gpt-4"})).status_code == 422
    await sql_exec(client, "UPDATE knowledge_bases SET embedding_target = 'semantic-bge'")
    busy = await client.post(f"/knowledge-bases/{kb['id']}/embeddings", headers=headers, json={"model": "semantic-minilm"})
    assert busy.status_code == 409 and "semantic-bge" in busy.json()["detail"]
    async with client.sessions() as s:  # what the server does at startup
        assert await reset_interrupted_embedding_jobs(s) == 1
    after = (await client.get(f"/knowledge-bases/{kb['id']}", headers=headers)).json()
    assert after["embedding_target"] is None and "interrupted" in after["embedding_error"]
    assert after["embedding_model"] == "hashed-128"


async def sql_exec(client, query):
    async with client.sessions() as s:
        await s.execute(text(query))
        await s.commit()
