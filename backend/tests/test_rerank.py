"""heuristic-rerank parity with the legacy JS golden, and the cross-encoder path with a FAKE scorer.

The golden (fixtures/golden/rerank_golden.json) comes from the real legacy rerankCandidates. The cross-encoder tests
use FakePairScorer: its scores are FAKE and say nothing about the real model's quality."""

import json
import sys
from pathlib import Path

import pytest

from app.services.rag import rerank_cross
from app.services.rag.embeddings import MissingMLPackage, ModelLoadError
from app.services.rag.rerank_cross import BATCH_SIZE, MAX_CANDIDATES, CrossEncoderReranker
from app.services.rag.rerank_heuristic import heuristic_score, rerank_heuristic
from app.services.rag.rerank_types import CROSS_LABEL, HEURISTIC_LABEL, RerankCandidate
from tests.fakes import FakePairScorer

GOLDEN = Path(__file__).resolve().parents[2] / "fixtures" / "golden"
RERANK = json.loads((GOLDEN / "rerank_golden.json").read_text(encoding="utf-8"))
RET = json.loads((GOLDEN / "retrieval_golden.json").read_text(encoding="utf-8"))
CHUNKING = json.loads((GOLDEN / "chunking.json").read_text(encoding="utf-8"))
CFG = RET["chunking_config_used_for_chunks"]
TEXTS = {(e["document"], c["chunk_index"]): c["text"] for e in CHUNKING["documents"] if e["config"] == CFG for c in e["chunks"]}
TEXT_OF = {c["id"]: TEXTS[(c["document"], c["chunk_index"])] for c in RET["corpus"]}


def cands(ids):
    return [RerankCandidate(i, TEXT_OF[i]) for i in ids]


@pytest.fixture(autouse=True)
def _reset_reranker():
    rerank_cross.set_scorer_factory(None)
    yield
    rerank_cross.set_scorer_factory(None)


# ---------------------------------------------------------------- heuristic-rerank vs the JS golden

def test_golden_has_five_questions():
    assert len(RERANK["questions"]) == 5 and all(len(q["reranked"]) == 10 for q in RERANK["questions"])


@pytest.mark.parametrize("q", RERANK["questions"], ids=lambda q: q["id"])
def test_heuristic_matches_the_js_golden(q):
    result = rerank_heuristic(q["question"], cands(q["input_order"]), top_k=10)
    assert result.reranker == HEURISTIC_LABEL == "heuristic-rerank"
    got = [(h.chunk_id, h.original_rank, h.new_rank, h.original_rank - h.new_rank, h.score) for h in result.hits]
    want = [(w["id"], w["original_rank"], w["rerank_rank"], w["rank_delta"], w["rerank_score"]) for w in q["reranked"]]
    assert got == want  # exact: same order and the same 4-dp scores


def test_heuristic_default_top_k_is_five_like_legacy():
    q = RERANK["questions"][0]
    assert len(rerank_heuristic(q["question"], cands(q["input_order"])).hits) == 5
    assert len(rerank_heuristic(q["question"], cands(q["input_order"]), top_k=None).hits) == 10


def test_heuristic_edge_cases():
    assert heuristic_score("", "some text here") == 0.0
    assert heuristic_score("the of", "anything") == 0.0  # stopwords only: no query tokens
    assert heuristic_score("vector search", "") == 0.0
    assert rerank_heuristic("q", []).hits == []
    assert all(0.0 <= heuristic_score("vector search index", t) <= 1.0 for t in list(TEXT_OF.values())[:20])


def test_heuristic_ties_keep_input_order():
    same = [RerankCandidate(f"c{i}", "identical text about vector search") for i in range(4)]
    assert [h.chunk_id for h in rerank_heuristic("vector search", same, top_k=None).hits] == ["c0", "c1", "c2", "c3"]


# ---------------------------------------------------------------- cross-encoder with a FAKE scorer

def test_cross_reorders_by_score_and_reports_ranks():
    scorer = FakePairScorer(lambda q, p: len(p))  # longer passage = higher FAKE score
    rr = CrossEncoderReranker(lambda: scorer)
    c = [RerankCandidate("a", "xx"), RerankCandidate("b", "xxxxxx"), RerankCandidate("c", "xxxx")]
    res = rr.rerank("question", c)
    assert res.reranker == CROSS_LABEL == "cross-encoder"
    assert [(h.chunk_id, h.original_rank, h.new_rank, h.score) for h in res.hits] == [("b", 2, 1, 6.0), ("c", 3, 2, 4.0), ("a", 1, 3, 2.0)]
    assert isinstance(res.latency_ms, float) and res.latency_ms >= 0


def test_cross_ties_keep_retrieval_order():
    rr = CrossEncoderReranker(lambda: FakePairScorer(lambda q, p: 1.0))
    res = rr.rerank("q", [RerankCandidate(i, "t") for i in "abc"])
    assert [h.chunk_id for h in res.hits] == ["a", "b", "c"]


def test_cross_scores_only_the_top_30_in_batches_of_16():
    scorer = FakePairScorer()
    res = CrossEncoderReranker(lambda: scorer).rerank("q", [RerankCandidate(f"c{i}", f"text {i}") for i in range(45)])
    assert (MAX_CANDIDATES, BATCH_SIZE) == (30, 16)
    assert [len(b) for b in scorer.calls] == [16, 14]
    assert len(res.hits) == 30
    assert {h.chunk_id for h in res.hits} == {f"c{i}" for i in range(30)}  # c30..c44 are neither scored nor returned
    assert sorted(h.new_rank for h in res.hits) == list(range(1, 31))
    assert all(p[0] == "q" for b in scorer.calls for p in b)


def test_cross_batches_exactly_16_and_empty():
    scorer = FakePairScorer()
    rr = CrossEncoderReranker(lambda: scorer)
    rr.rerank("q", [RerankCandidate(i, "t") for i in range(16)])
    assert [len(b) for b in scorer.calls] == [16]
    assert rr.rerank("q", []).hits == []


def test_cross_is_lazy_and_loads_once():
    loads = []

    def factory():
        loads.append(1)
        return FakePairScorer()

    rr = CrossEncoderReranker(factory)
    assert not rr.loaded and loads == []
    rr.rerank("q", [RerankCandidate("a", "t")])
    rr.rerank("q", [RerankCandidate("a", "t")])
    assert rr.loaded and loads == [1]


def test_cross_rejects_a_scorer_with_the_wrong_number_of_scores():
    class Bad:
        def score(self, pairs):
            return [0.0]

    with pytest.raises(ValueError, match="scores for 2 pairs"):
        CrossEncoderReranker(lambda: Bad()).rerank("q", [RerankCandidate("a", "t"), RerankCandidate("b", "t")])


def test_missing_package_gives_the_clear_install_error_and_no_fallback(monkeypatch):
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)  # makes `import sentence_transformers` fail
    rr = CrossEncoderReranker()  # the real, default scorer
    with pytest.raises(MissingMLPackage) as err:
        rr.rerank("vector search", cands(RERANK["questions"][0]["input_order"]))
    text = str(err.value)
    assert "sentence-transformers" in text and "pip install torch --index-url https://download.pytorch.org/whl/cpu" in text
    assert 'pip install -e ".[ml]"' in text and "no silent fallback" in text
    assert isinstance(err.value, ModelLoadError)
    assert not rr.loaded


def test_label_constants_are_exact():
    assert (CROSS_LABEL, HEURISTIC_LABEL) == ("cross-encoder", "heuristic-rerank")


# ---------------------------------------------------------------- real model: run on your machine only

@pytest.mark.models
def test_real_cross_encoder_prefers_the_relevant_passage():
    rr = CrossEncoderReranker()
    res = rr.rerank("Where is the cat?", [RerankCandidate("stocks", "Stock markets fell sharply today."),
                                          RerankCandidate("cat", "A cat sits on the mat in the kitchen.")])
    assert res.hits[0].chunk_id == "cat" and res.latency_ms > 0
