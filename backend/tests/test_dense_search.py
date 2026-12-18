"""stored hashed embeddings, pgvector dense search, SQL metadata filters (database tests).
The vectors are the heuristic hashed ones, not neural. Semantic ids are covered with a FAKE encoder in test_embeddings_ingestion.py (7b)."""

import math
import uuid

import pytest
from sqlalchemy import text

from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.services.rag.dense import dense_search
from app.services.rag.embeddings_hashed import cosine, embed_text
from app.services.rag.filters import ChunkFilters, filter_clauses, make_filters
from app.services.rag.text import embed_query
from tests.conftest import make_tenant
from tests.test_ingestion_api import make_doc, wait_done
from tests.test_knowledge_api import new_kb
from tests.test_workspaces_api import sign_up

MODEL = "hashed-128"
# (document index, page, section, text)
ROWS = [
    (0, 1, "Intro", "retrieval augmented generation finds passages first"),
    (0, 2, "Chunking Methods", "chunking splits long documents into smaller passages"),
    (0, 3, "Costs", "pricing and cost budget for embedding storage"),
    (1, None, None, "bm25 keyword search ranks documents by term frequency"),
    (1, 5, "Costs", "vector memory footprint of the index"),
]


async def corpus(session, scope, model=MODEL):
    kb = await KnowledgeBaseRepository(session, scope).add(name="kb")
    docs = [await DocumentRepository(session, scope).add(knowledge_base_id=kb.id, name=n, file_type="txt") for n in ("a.txt", "b.txt")]
    repo = ChunkRepository(session, scope)
    rows = await repo.add_many(
        [
            {"knowledge_base_id": kb.id, "document_id": docs[d].id, "document_name": docs[d].name, "text": t,
             "page": page, "section": section, "chunk_index": i, "embedding_model": model}
            for i, (d, page, section, t) in enumerate(ROWS)
        ]
    )
    await repo.add_embeddings(model, [(r.id, embed_text(r.text, model)) for r in rows])
    return kb, docs, rows, repo


def ids_of(hits):
    return {h.chunk_id for h in hits}


async def test_ranking_and_similarity_match_python_cosine(session):
    _, scope = (await make_tenant(session))[1:]
    kb, _, rows, _ = await corpus(session, scope)
    hits = await dense_search(session, scope, kb.id, MODEL, "retrieval augmented generation", 3)
    assert len(hits) == 3 and hits[0].chunk_id == rows[0].id
    qv = embed_query("retrieval augmented generation", MODEL)
    by_id = {r.id: r for r in rows}
    for h in hits:  # similarity = 1 - distance = cosine (float32 storage: tiny difference)
        assert h.similarity == pytest.approx(cosine(qv, embed_text(by_id[h.chunk_id].text, MODEL)), abs=1e-5)
    assert [h.similarity for h in hits] == sorted((h.similarity for h in hits), reverse=True)
    assert (await dense_search(session, scope, kb.id, MODEL, "bm25 keyword ranking", 1))[0].chunk_id == rows[3].id
    assert (await dense_search(session, scope, kb.id, MODEL, "cost of embedding storage", 1))[0].chunk_id == rows[2].id
    assert len(await dense_search(session, scope, kb.id, MODEL, "anything", 50)) == 5  # limit above corpus size


async def test_query_padding_stored_dims_and_zero_vector(session):
    _, scope = (await make_tenant(session))[1:]
    kb, _, rows, repo = await corpus(session, scope)
    stored = await repo.get_embedding(rows[0].id, MODEL)
    assert stored.dims == 128 and len(stored.embedding) == 384 and all(x == 0 for x in stored.embedding[128:])
    hits = await repo.dense_search(kb.id, MODEL, embed_text("retrieval", MODEL), 2)  # 128-dim query is padded to 384
    assert hits[0].chunk_id == rows[0].id
    zero = await dense_search(session, scope, kb.id, MODEL, "the of and", 5)  # stopword-only query falls back to the raw text, still no NaN
    assert all(not math.isnan(h.similarity) for h in zero)
    with pytest.raises(ValueError):
        await repo.dense_search(kb.id, MODEL, embed_text("x", MODEL), 0)


async def test_model_and_kb_are_respected(session):
    _, scope = (await make_tenant(session))[1:]
    kb, _, _, repo = await corpus(session, scope)
    assert await repo.dense_search(kb.id, "semantic-minilm", embed_text("retrieval", MODEL), 5) == []  # nothing stored for it
    other = await KnowledgeBaseRepository(session, scope).add(name="other")
    assert await repo.dense_search(other.id, MODEL, embed_text("retrieval", MODEL), 5) == []
    assert await dense_search(session, scope, kb.id, "semantic-minilm", "retrieval", 5) == []  # FAKE encoder; no rows for it


async def search(session, scope, kb, **f):
    return ids_of(await dense_search(session, scope, kb.id, MODEL, "retrieval augmented generation", 50, make_filters(**f)))


async def test_filters_match_legacy_filter_chunks(session):
    _, scope = (await make_tenant(session))[1:]
    kb, docs, rows, _ = await corpus(session, scope)
    ids = lambda *ix: {rows[i].id for i in ix}  # noqa: E731
    assert await search(session, scope, kb) == ids(0, 1, 2, 3, 4)
    assert await search(session, scope, kb, document_ids=[docs[1].id]) == ids(3, 4)
    assert await search(session, scope, kb, document_ids=[docs[0].id, str(docs[1].id)]) == ids(0, 1, 2, 3, 4)
    assert await search(session, scope, kb, document_ids=[None]) == ids(0, 1, 2, 3, 4)  # empty values are dropped
    assert await search(session, scope, kb, section="  COSTS ") == ids(2, 4)  # trimmed, case-insensitive
    assert await search(session, scope, kb, section="method") == ids(1)  # substring
    assert await search(session, scope, kb, section="%") == set() and await search(session, scope, kb, section="_ntro") == set()
    assert await search(session, scope, kb, section="zzz") == set()  # a chunk with no section never matches
    assert await search(session, scope, kb, page_min=2) == ids(1, 2, 4)  # no page counts as 0
    assert await search(session, scope, kb, page_max=2) == ids(0, 1, 3)
    assert await search(session, scope, kb, page_min=2, page_max=3) == ids(1, 2)
    assert await search(session, scope, kb, page_min=0, page_max=0) == ids(0, 1, 2, 3, 4)  # 0 means no bound (legacy)
    assert await search(session, scope, kb, document_ids=[docs[0].id], section="costs", page_min=3) == ids(2)
    assert await search(session, scope, kb, document_ids=[docs[0].id], section="costs", page_min=4) == set()
    assert await ChunkRepository(session, scope).count(*filter_clauses(make_filters(section="costs"))) == 2
    assert filter_clauses(None) == [] and filter_clauses(ChunkFilters()) == []


def test_make_filters_normalises_input():
    d = uuid.uuid4()
    f = make_filters(document_ids=[str(d), None, ""], section="  Costs ", page_min=0, page_max=7)
    assert f == ChunkFilters((d,), "Costs", None, 7)
    assert make_filters() == ChunkFilters()


async def test_another_user_gets_nothing(session):
    (_, _, scope_a), (_, _, scope_b) = await make_tenant(session), await make_tenant(session)
    kb, docs, rows, _ = await corpus(session, scope_a)
    assert len(await dense_search(session, scope_a, kb.id, MODEL, "retrieval", 5)) == 5
    assert await dense_search(session, scope_b, kb.id, MODEL, "retrieval", 5) == []
    assert await dense_search(session, scope_b, kb.id, MODEL, "retrieval", 5, make_filters(document_ids=[docs[0].id])) == []
    with pytest.raises(ValueError):  # a caller cannot slip another table's clause past the scope
        await ChunkRepository(session, scope_b).dense_search(kb.id, MODEL, embed_text("x", MODEL), 5, text("1=1"))


async def embeddings_for(session, where="true", **params):
    return await session.scalar(text(f"SELECT count(*) FROM chunk_embeddings e JOIN chunks c ON c.id = e.chunk_id WHERE {where}"), params)


async def test_cascade_removes_embeddings(session):
    _, scope = (await make_tenant(session))[1:]
    kb, docs, rows, repo = await corpus(session, scope)
    assert await embeddings_for(session) == 5
    await repo.delete_for_document(docs[0].id)  # what reprocess and document delete do
    assert await embeddings_for(session) == 2
    assert await dense_search(session, scope, kb.id, MODEL, "retrieval", 5) and not ids_of(await dense_search(session, scope, kb.id, MODEL, "retrieval", 5)) & {rows[0].id, rows[1].id, rows[2].id}
    await KnowledgeBaseRepository(session, scope).delete(kb.id)
    assert await embeddings_for(session) == 0


HASHED_TEXT = "\n\n".join(f"Section {i}:\n\nRetrieval augmented generation finds passages first. Paragraph {i} adds more words so that chunks exist." for i in range(1, 9))


async def test_pipeline_embeds_hashed_and_cascades(client):
    user_id, headers = await sign_up(client, "emb@example.com")
    kb = (await new_kb(client, headers, embedding_model=MODEL, chunking_strategy="recursive", chunk_size=300, chunk_overlap=30)).json()
    _, doc_id = await make_doc(client, headers, kb["id"], "g.txt", HASHED_TEXT.encode(), "text/plain")
    doc = await wait_done(client, headers, kb["id"], doc_id)
    assert doc["status"] == "ready" and doc["error"] == "" and doc["embedding_model"] == MODEL and doc["chunk_count"] > 2

    async def count(where="true", **p):
        async with client.sessions() as s:
            return await embeddings_for(s, where, **p)

    mine = "c.document_id = CAST(:d AS uuid)"
    assert await count(mine, d=doc_id) == doc["chunk_count"]
    async with client.sessions() as s:
        assert await s.scalar(text("SELECT count(*) FROM chunk_embeddings WHERE model = 'hashed-128' AND dims = 128")) == doc["chunk_count"]
    assert (await client.post(f"/documents/{doc_id}/reprocess", headers=headers)).status_code == 202
    again = await wait_done(client, headers, kb["id"], doc_id)
    assert again["status"] == "ready" and await count() == again["chunk_count"]  # old vectors cascaded away, new ones stored
    assert (await client.delete(f"/documents/{doc_id}", headers=headers)).status_code == 204
    assert await count() == 0
