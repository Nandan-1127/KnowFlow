"""BM25 from statistics stored in Postgres equals the in-memory BM25 of 6b and the JS golden.
Real BM25 over the legacy (heuristic) tokenizer; the golden is fixtures/golden/retrieval_golden.json."""

import json
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.dialects import postgresql

from app.models import Chunk
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.scope import open_scope
from app.scripts.backfill_term_stats import backfill
from app.services.rag.bm25 import bm25_raw_score, build_corpus_stats, term_stats
from app.services.rag.bm25_db import Bm25NotReady, bm25_search, normalise_sparse
from app.services.rag.filters import make_filters
from app.services.rag.fusion import bm25_rank
from app.services.rag.text import tokenize
from tests.conftest import make_tenant
from tests.test_ingestion_api import TEXT, make_doc, uid, wait_done
from tests.test_knowledge_api import new_kb, workspace_id
from tests.test_workspaces_api import sign_up

GOLDEN = Path(__file__).resolve().parents[2] / "fixtures" / "golden"
RET = json.loads((GOLDEN / "retrieval_golden.json").read_text(encoding="utf-8"))
CHUNKING = json.loads((GOLDEN / "chunking.json").read_text(encoding="utf-8"))
CFG = RET["chunking_config_used_for_chunks"]
TOL = 1e-6
TEXTS = {(e["document"], c["chunk_index"]): c["text"] for e in CHUNKING["documents"] if e["config"] == CFG for c in e["chunks"]}
DOC_NAMES = list(dict.fromkeys(c["document"] for c in RET["corpus"]))
QUESTIONS = RET["questions"]


def meta(entry):
    """Synthetic page / section so the filters have something to act on (the golden has no filters)."""
    return entry["chunk_index"] + 1, "Alpha part" if entry["chunk_index"] % 2 == 0 else "Beta part"


async def corpus(session, scope):
    kb = await KnowledgeBaseRepository(session, scope).add(name="kb")
    docs = {n: await DocumentRepository(session, scope).add(knowledge_base_id=kb.id, name=n, file_type="txt") for n in DOC_NAMES}
    repo = ChunkRepository(session, scope)
    rows, specs = [], []
    for c in RET["corpus"]:
        body = TEXTS[(c["document"], c["chunk_index"])]
        freqs, count = term_stats(tokenize(body))
        page, section = meta(c)
        rows.append({"knowledge_base_id": kb.id, "document_id": docs[c["document"]].id, "document_name": c["document"], "text": body,
                     "page": page, "section": section, "chunk_index": c["chunk_index"], "term_freqs": freqs, "term_count": count})
        specs.append(c)
    created = await repo.add_many(rows)
    return kb, docs, {c["id"]: r.id for c, r in zip(specs, created)}, repo


def reference(question, keep):
    """The 6b in-memory BM25 over the pool `keep(entry)` selects: [(golden id, normalised, raw)] for positive raw scores."""
    pool = [c for c in RET["corpus"] if keep(c)]
    tokens = [tokenize(TEXTS[(c["document"], c["chunk_index"])]) for c in pool]
    stats, qt = build_corpus_stats(tokens), tokenize(question)
    ranked = bm25_rank([c["id"] for c in pool], [bm25_raw_score(qt, t, stats) for t in tokens])
    return [(r.id, r.score, r.bm25_score) for r in ranked if r.bm25_score > 0]


def assert_same(hits, expected, id_of):
    assert len(hits) == len(expected)
    assert sorted(h.chunk_id for h in hits) == sorted(id_of[e[0]] for e in expected)
    for h, e in zip(hits, expected):
        assert h.score == pytest.approx(e[1], abs=TOL) and h.bm25_score == pytest.approx(e[2], abs=TOL)
    # no positive ties in this corpus, so the order must be identical too
    assert [h.chunk_id for h in hits] == [id_of[e[0]] for e in expected]


@pytest.mark.parametrize("q", QUESTIONS, ids=[q["id"] for q in QUESTIONS])
async def test_db_bm25_equals_js_golden(session, q):
    _, scope = (await make_tenant(session))[1:]
    kb, _, id_of, _ = await corpus(session, scope)
    hits = await bm25_search(session, scope, kb.id, q["question"], 50)
    golden = [e for e in q["methods"]["bm25"] if e["bm25_score"]]  # top-10 of the JS; zero-score chunks are not returned here
    assert [h.chunk_id for h in hits[: len(golden)]] == [id_of[e["id"]] for e in golden]
    for h, e in zip(hits, golden):
        assert h.score == pytest.approx(e["score"], abs=TOL) and h.bm25_score == pytest.approx(e["bm25_score"], abs=TOL)
    if len(golden) < 10:  # golden shows every positive chunk
        assert len(hits) == len(golden)


async def test_db_bm25_equals_in_memory_on_every_question(session):
    _, scope = (await make_tenant(session))[1:]
    kb, _, id_of, _ = await corpus(session, scope)
    for q in QUESTIONS:
        assert_same(await bm25_search(session, scope, kb.id, q["question"], 50), reference(q["question"], lambda c: True), id_of)
    assert any(reference(q["question"], lambda c: True) for q in QUESTIONS)  # not vacuous


async def test_filters_define_the_pool(session):
    """N, average length and document frequency are computed over the filtered pool, as in legacy."""
    _, scope = (await make_tenant(session))[1:]
    kb, docs, id_of, _ = await corpus(session, scope)
    second = DOC_NAMES[1]
    cases = [
        (dict(document_ids=[docs[second].id]), lambda c: c["document"] == second),
        (dict(page_min=2, page_max=4), lambda c: 2 <= c["chunk_index"] + 1 <= 4),
        (dict(section="beta"), lambda c: c["chunk_index"] % 2 == 1),
        (dict(document_ids=[docs[DOC_NAMES[0]].id], section="ALPHA ", page_min=2), lambda c: c["document"] == DOC_NAMES[0] and c["chunk_index"] % 2 == 0 and c["chunk_index"] + 1 >= 2),
    ]
    checked = 0
    for filt, keep in cases:
        for q in QUESTIONS:
            expected = reference(q["question"], keep)
            checked += bool(expected)
            assert_same(await bm25_search(session, scope, kb.id, q["question"], 50, make_filters(**filt)), expected, id_of)
    assert checked > 10
    assert await bm25_search(session, scope, kb.id, "retrieval", 5, make_filters(section="no such section")) == []


async def test_edge_cases(session):
    _, scope = (await make_tenant(session))[1:]
    kb, _, id_of, _ = await corpus(session, scope)
    query = QUESTIONS[0]["question"]
    assert len(await bm25_search(session, scope, kb.id, query, 1)) == 1
    assert await bm25_search(session, scope, kb.id, "the of and", 5) == []  # only stopwords
    assert await bm25_search(session, scope, kb.id, "zzzxqj", 5) == []  # no chunk contains it
    empty = await KnowledgeBaseRepository(session, scope).add(name="empty")
    assert await bm25_search(session, scope, empty.id, query, 5) == []
    with pytest.raises(ValueError):
        await bm25_search(session, scope, kb.id, query, 0)


async def test_another_user_gets_nothing(session):
    (_, _, scope_a), (_, _, scope_b) = await make_tenant(session), await make_tenant(session)
    kb, docs, _, _ = await corpus(session, scope_a)
    query = QUESTIONS[0]["question"]
    assert await bm25_search(session, scope_a, kb.id, query, 5)
    assert await bm25_search(session, scope_b, kb.id, query, 5) == []
    assert await bm25_search(session, scope_b, kb.id, query, 5, make_filters(document_ids=[docs[DOC_NAMES[0]].id])) == []
    with pytest.raises(ValueError):  # filters cannot smuggle raw SQL past the scope
        await ChunkRepository(session, scope_b).bm25_stats(kb.id, ["x"], text("1=1"))


async def test_chunks_without_statistics_are_reported(session):
    _, scope = (await make_tenant(session))[1:]
    kb, docs, _, repo = await corpus(session, scope)
    extra = await DocumentRepository(session, scope).add(knowledge_base_id=kb.id, name="old.txt", file_type="txt")
    await repo.add_many([{"knowledge_base_id": kb.id, "document_id": extra.id, "document_name": "old.txt", "text": "retrieval", "chunk_index": 0}])
    query = QUESTIONS[0]["question"]
    with pytest.raises(Bm25NotReady, match="backfill_term_stats"):
        await bm25_search(session, scope, kb.id, query, 5)
    assert await bm25_search(session, scope, kb.id, query, 5, make_filters(document_ids=[docs[DOC_NAMES[0]].id]))  # pool excludes it


async def test_queries_never_select_chunk_text(session):
    _, scope = (await make_tenant(session))[1:]
    kb, _, _, repo = await corpus(session, scope)
    for stmt in (repo.bm25_stats_stmt(kb.id, ["retriev", "chunk"]), repo.bm25_candidates_stmt(kb.id, ["retriev", "chunk"])):
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        select_list = sql.split("FROM")[0]
        assert "chunks.text" not in select_list and "chunks.term_freqs," not in select_list and "chunks.term_freqs AS" not in select_list
        assert str(Chunk.__table__.c.text) not in [str(c) for c in stmt.selected_columns]
    assert "count(*)" in str(repo.bm25_stats_stmt(kb.id, ["x"]).compile(dialect=postgresql.dialect())).lower()


def test_normalise_sparse():
    assert normalise_sparse([], 5) == []
    assert normalise_sparse([2.0, 1.0], 5) == [1.0, 0.5]  # other chunks score 0, so the pool minimum is 0
    assert normalise_sparse([2.0, 1.0], 2) == [1.0, 0.0]  # every chunk matched: true min-max
    assert normalise_sparse([3.0], 1) == [0.0]  # single chunk, span falls back to 1: (3-3)/1, as legacy


async def test_pipeline_stores_term_stats_and_backfill_fills_gaps(client):
    user_id, headers = await sign_up(client, "terms@example.com")
    kb = (await new_kb(client, headers, chunking_strategy="recursive", chunk_size=300, chunk_overlap=30)).json()
    _, doc_id = await make_doc(client, headers, kb["id"], "g.txt", TEXT.encode(), "text/plain")
    doc = await wait_done(client, headers, kb["id"], doc_id)
    assert doc["status"] == "ready"

    async def rows():
        async with client.sessions() as s:
            result = await s.execute(text("SELECT text, term_freqs, term_count FROM chunks WHERE document_id = CAST(:d AS uuid)"), {"d": doc_id})
            return [(t, json.loads(f) if isinstance(f, str) else f, c) for t, f, c in result.all()]

    def correct(found):
        return len(found) == doc["chunk_count"] and all(f == term_stats(tokenize(t))[0] and c == len(tokenize(t)) and f for t, f, c in found)

    assert correct(await rows())  # written at ingestion

    async with client.sessions() as s:  # simulate chunks from before migration 0004
        await s.execute(text("UPDATE chunks SET term_freqs = NULL, term_count = NULL"))
        await s.commit()
    ws = uid(await workspace_id(client, headers))
    async with client.sessions() as s:
        with pytest.raises(Bm25NotReady):
            await bm25_search(s, await open_scope(s, uid(user_id), ws), uid(kb["id"]), "retrieval passages", 5)
    assert await backfill(client.sessions, batch=3) == doc["chunk_count"]  # small batches exercise the loop
    assert correct(await rows())
    assert await backfill(client.sessions) == 0  # nothing left, safe to re-run
    async with client.sessions() as s:
        hits = await bm25_search(s, await open_scope(s, uid(user_id), ws), uid(kb["id"]), "retrieval passages", 5)
        assert hits and 0.0 <= hits[0].score <= 1.0
