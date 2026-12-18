"""retrieve(): which searches and which fusion each mode runs, and the candidate depth. The searches are replaced
by recorders returning nothing, so this checks routing only (ranking quality is test_retrieval_service.py)."""

import pytest

import app.services.rag.retrieval as retrieval
from app.repositories.knowledge import KnowledgeBaseRepository
from tests.conftest import make_tenant


@pytest.fixture
def calls(monkeypatch):
    log = []

    async def dense(session, scope, kb_id, model, query, depth, filters):
        log.append(("dense", model, depth))
        return []

    async def bm25(session, scope, kb_id, query, depth, filters):
        log.append(("bm25", depth))
        return []

    def merge(d, b):
        log.append(("merge",))
        return []

    def rrf(d, b):
        log.append(("rrf",))
        return []

    monkeypatch.setattr(retrieval, "_dense_list", dense)
    monkeypatch.setattr(retrieval, "_bm25_list", bm25)
    monkeypatch.setattr(retrieval, "merge_scores", merge)
    monkeypatch.setattr(retrieval, "reciprocal_rank_fusion", rrf)
    return log


async def _kb(session):
    _, _, scope = await make_tenant(session)
    kb = await KnowledgeBaseRepository(session, scope).add(name="kb", embedding_model="hashed-128")
    return scope, kb


@pytest.mark.parametrize("mode, expected", [
    ("dense", ["dense"]),
    ("bm25", ["bm25"]),
    ("hybrid", ["dense", "bm25", "merge"]),
    ("rrf", ["dense", "bm25", "rrf"]),
])
async def test_each_mode_runs_only_its_searches_and_fusion(session, calls, mode, expected):
    scope, kb = await _kb(session)
    assert await retrieval.retrieve(session, scope, kb.id, "q", mode, 5) == []
    assert [c[0] for c in calls] == expected


async def test_dense_uses_the_kbs_active_model_and_depth_grows_with_top_k(session, calls):
    scope, kb = await _kb(session)
    await retrieval.retrieve(session, scope, kb.id, "q", "dense", 3)
    await retrieval.retrieve(session, scope, kb.id, "q", "dense", retrieval.CANDIDATE_DEPTH + 7)
    assert calls == [("dense", "hashed-128", retrieval.CANDIDATE_DEPTH),
                     ("dense", "hashed-128", retrieval.CANDIDATE_DEPTH + 7)]


async def test_bad_arguments_fail_before_any_search_runs(session, calls):
    scope, kb = await _kb(session)
    for args in (("q", "fuzzy", 5), ("q", "dense", 0)):
        with pytest.raises(ValueError):
            await retrieval.retrieve(session, scope, kb.id, *args)
    with pytest.raises(ValueError, match="Unknown reranker"):
        await retrieval.retrieve(session, scope, kb.id, "q", "dense", 5, rerank="magic")
    assert calls == []
