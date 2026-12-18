"""retrieve(rerank=...) over the fixture corpus in Postgres. Cross-encoder tests use a FAKE scorer."""


import pytest

from app.services.rag import rerank_cross
from app.services.rag.embeddings import MissingMLPackage
from app.services.rag.retrieval import RERANK_DEPTH, retrieve
from tests.conftest import make_tenant
from tests.fakes import FakePairScorer
from tests.test_retrieval_service import MODEL, QUESTIONS, corpus

QUESTION = QUESTIONS[0]["question"]


@pytest.fixture(autouse=True)
def _reset_reranker():
    rerank_cross.set_scorer_factory(None)
    yield
    rerank_cross.set_scorer_factory(None)


async def setup(session):
    _, scope = (await make_tenant(session))[1:]
    kb, _, _ = await corpus(session, scope, model=MODEL)
    return scope, kb


async def test_none_leaves_results_unchanged_and_unlabelled(session):
    scope, kb = await setup(session)
    plain = await retrieve(session, scope, kb.id, QUESTION, "bm25", 5)
    none = await retrieve(session, scope, kb.id, QUESTION, "bm25", 5, rerank="none")
    assert plain == none and plain
    assert all(r.reranker is None and r.original_rank is None and r.new_rank is None and r.rerank_ms is None for r in none)


async def test_heuristic_rerank_fields_and_order(session):
    scope, kb = await setup(session)
    base = await retrieve(session, scope, kb.id, QUESTION, "hybrid", RERANK_DEPTH)
    out = await retrieve(session, scope, kb.id, QUESTION, "hybrid", 5, rerank="heuristic-rerank")
    assert len(out) == 5
    assert all(r.reranker == "heuristic-rerank" for r in out)
    assert [r.rank for r in out] == [r.new_rank for r in out] == [1, 2, 3, 4, 5]
    assert [r.rerank_score for r in out] == sorted((r.rerank_score for r in out), reverse=True)
    orig = {r.chunk_id: r.rank for r in base}
    assert all(r.original_rank == orig[r.chunk_id] for r in out)  # original_rank = rank before reranking
    assert len({r.rerank_ms for r in out}) == 1 and out[0].rerank_ms >= 0
    assert all(r.score == next(b.score for b in base if b.chunk_id == r.chunk_id) for r in out)  # retrieval score kept


async def test_cross_encoder_with_fake_scorer(session):
    scorer = FakePairScorer()
    rerank_cross.set_scorer_factory(lambda: scorer)
    scope, kb = await setup(session)
    out = await retrieve(session, scope, kb.id, QUESTION, "hybrid", 3, rerank="cross-encoder")
    assert len(out) == 3 and all(r.reranker == "cross-encoder" for r in out)
    assert [r.new_rank for r in out] == [1, 2, 3]
    assert sum(len(b) for b in scorer.calls) <= 30 and all(len(b) <= 16 for b in scorer.calls)
    assert all(p[0] == QUESTION for b in scorer.calls for p in b)


async def test_cross_encoder_missing_package_raises_no_fallback(session, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    scope, kb = await setup(session)
    with pytest.raises(MissingMLPackage):
        await retrieve(session, scope, kb.id, QUESTION, "bm25", 3, rerank="cross-encoder")


async def test_unknown_reranker_is_rejected(session):
    scope, kb = await setup(session)
    with pytest.raises(ValueError, match="Unknown reranker"):
        await retrieve(session, scope, kb.id, QUESTION, "bm25", 3, rerank="colbert")
