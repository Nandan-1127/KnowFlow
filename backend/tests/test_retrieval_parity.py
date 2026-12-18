"""Parity with fixtures/golden/retrieval_golden.json (JS BM25 / dense / hybrid / RRF / assessEvidence).
Pure functions only, no database; corpus stats are built in memory from the fixture chunks (tests only)."""

import json
from pathlib import Path

import pytest

from app.services.rag.bm25 import CorpusStats, bm25_raw_score, build_corpus_stats
from app.services.rag.embeddings_hashed import embed_text
from app.services.rag.evidence import assess_evidence
from app.services.rag.fusion import (
    Scored,
    bm25_rank,
    dense_rank,
    merge_scores,
    normalise,
    reciprocal_rank_fusion,
)
from app.services.rag.text import embed_query, js_round, tokenize

GOLDEN = Path(__file__).resolve().parents[2] / "fixtures" / "golden"
RET = json.loads((GOLDEN / "retrieval_golden.json").read_text(encoding="utf-8"))
CHUNKING = json.loads((GOLDEN / "chunking.json").read_text(encoding="utf-8"))
CFG = RET["chunking_config_used_for_chunks"]
MODEL = RET["embedding_model"]
EVIDENCE_K = RET["params"]["evidence_k"]
TOL = 1e-6


def _build_corpus() -> dict[str, str]:
    texts = {(e["document"], c["chunk_index"]): c["text"] for e in CHUNKING["documents"] if e["config"] == CFG for c in e["chunks"]}
    return {c["id"]: texts[(c["document"], c["chunk_index"])] for c in RET["corpus"]}


CORPUS = _build_corpus()
IDS = list(CORPUS)
TOKENS = [tokenize(CORPUS[i]) for i in IDS]
STATS = build_corpus_stats(TOKENS)
VECTORS = [(i, embed_text(CORPUS[i], MODEL)) for i in IDS]
QUESTIONS = {q["id"]: q for q in RET["questions"]}


def _run(question: str) -> dict[str, list[Scored]]:
    qt = tokenize(question)
    bm25 = bm25_rank(IDS, [bm25_raw_score(qt, t, STATS) for t in TOKENS])
    dense = dense_rank(embed_query(question, MODEL), VECTORS)
    return {"bm25": bm25, "dense": dense, "hybrid": merge_scores(dense, bm25), "rrf": reciprocal_rank_fusion(dense, bm25)}


def test_corpus_matches_golden():
    assert len(IDS) == len(RET["corpus"]) == 18
    for c in RET["corpus"]:
        assert len(CORPUS[c["id"]]) == c["text_chars"]
    assert len(QUESTIONS) == 20


@pytest.mark.parametrize("qid", list(QUESTIONS))
def test_scores_match_js(qid):
    q = QUESTIONS[qid]
    got = _run(q["question"])
    for method in ("bm25", "dense", "hybrid", "rrf"):
        exp = q["methods"][method]
        top = got[method][: len(exp)]
        for g, e in zip(top, exp):
            assert g.score == pytest.approx(e["score"], abs=TOL), (qid, method, e["id"])
            for field in ("bm25_score", "dense_score"):
                if e[field] is None:
                    assert getattr(g, field) is None, (qid, method, field)
                else:
                    assert getattr(g, field) == pytest.approx(e[field], abs=TOL), (qid, method, field)


@pytest.mark.parametrize("qid", list(QUESTIONS))
def test_rankings_match_js(qid):
    q = QUESTIONS[qid]
    got = _run(q["question"])
    # dense and hybrid: exact id order. bm25 (many exact-zero ties keep input order) and rrf: also compared.
    for method in ("dense", "hybrid", "bm25", "rrf"):
        assert [r.id for r in got[method][: len(q["methods"][method])]] == [e["id"] for e in q["methods"][method]], (qid, method)


@pytest.mark.parametrize("qid", list(QUESTIONS))
def test_evidence_matches_js(qid):
    q = QUESTIONS[qid]
    got = _run(q["question"])
    for method in ("bm25", "dense", "hybrid", "rrf"):
        ev = [{"text": CORPUS[r.id], "score": js_round(r.score * 10000) / 10000} for r in got[method][:EVIDENCE_K]]
        out = assess_evidence(ev, q["question"])
        exp = q["evidence"][method]
        assert out["sufficient"] == exp["sufficient"], (qid, method)
        assert out["evidence_count"] == exp["evidence_count"]
        assert out["top_score"] == pytest.approx(exp["top_score"], abs=TOL)
        assert out["coverage"] == pytest.approx(exp["coverage"], abs=TOL)


def test_evidence_flags_not_all_equal():
    # guard against a vacuous comparison: the fixture must contain both sufficient and insufficient cases
    flags = {q["evidence"][m]["sufficient"] for q in RET["questions"] for m in q["evidence"]}
    assert flags == {True, False}


def test_bm25_edge_cases():
    empty = build_corpus_stats([])
    assert empty == CorpusStats(total=0, avgdl=0.0, df={})
    assert bm25_raw_score(["x"], [], empty) == 0.0
    assert bm25_raw_score([], ["a"], build_corpus_stats([["a"]])) == 0.0
    assert normalise([], "bm25_score") == []
    # all-equal raw scores: span falls back to 1, every score 0, order preserved
    flat = bm25_rank(["a", "b", "c"], [0.0, 0.0, 0.0])
    assert [r.id for r in flat] == ["a", "b", "c"] and all(r.score == 0 for r in flat)


def test_fusion_edge_cases():
    assert reciprocal_rank_fusion([], []) == []
    only_dense = reciprocal_rank_fusion([Scored("a", 1.0, dense_score=0.5)], [])
    assert only_dense[0].score == 1.0 and only_dense[0].bm25_score is None
    # missing from one list counts as 0 there
    merged = merge_scores([Scored("a", 1.0, dense_score=0.9)], [Scored("b", 1.0, bm25_score=3.0)])
    assert {r.id: round(r.score, 6) for r in merged} == {"a": 0.55, "b": 0.45}


def test_evidence_edge_cases():
    assert assess_evidence([], "what is rag") == {"top_score": 0, "coverage": 0, "sufficient": False, "evidence_count": 0}
    assert assess_evidence([{"text": "x", "score": 0.9}], "the of")["sufficient"] is False  # no query tokens
    # rerank_score wins over score; halves round up like JS Math.round
    out = assess_evidence([{"text": "alpha beta", "score": 0.1, "rerank_score": 0.0005}], "alpha")
    assert out["top_score"] == 0.001 and out["coverage"] == 1 and out["sufficient"] is True
