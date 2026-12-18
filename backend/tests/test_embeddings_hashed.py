"""Hashed embedding parity with fixtures/golden/embeddings.json (vectors within 1e-6) plus the
question ranking recorded in fixtures/golden/metrics.json (cosine scores within 1e-9). No database."""

import json
from pathlib import Path

import pytest

from app.services.rag.embeddings_hashed import cosine, embed_text, embedding_dims, fnv1a, tokenize

GOLDEN = Path(__file__).resolve().parents[2] / "fixtures" / "golden"
EMB = json.loads((GOLDEN / "embeddings.json").read_text(encoding="utf-8"))
CHUNKING = json.loads((GOLDEN / "chunking.json").read_text(encoding="utf-8"))
METRICS = json.loads((GOLDEN / "metrics.json").read_text(encoding="utf-8"))
CFG = EMB["chunking_config_used_for_chunks"]


def chunk_texts() -> dict[tuple[str, int], str]:
    out = {}
    for entry in CHUNKING["documents"]:
        if entry["config"] == CFG:
            for c in entry["chunks"]:
                out[(entry["document"], c["chunk_index"])] = c["text"]
    return out


TEXTS = chunk_texts()


def close(got, want, tol=1e-6):
    assert len(got) == len(want)
    worst = max((abs(a - b) for a, b in zip(got, want)), default=0.0)
    assert worst <= tol, f"max difference {worst}"


def test_model_dims_match_golden_models():
    for m in EMB["models"]:
        assert embedding_dims(m["id"]) == m["dims"]
    assert embedding_dims("unknown-model") == 256


def test_fnv1a_known_values():
    assert fnv1a("") == 0x811C9DC5
    assert fnv1a("a") == 0xE40C292C  # standard FNV-1a 32-bit test vector
    assert fnv1a("foobar") == 0xBF9CF968


def test_tokenizer_basics():
    assert tokenize("The Chunking strategies compared") == ["chunk", "strategy", "compar"]  # stop word dropped, crude stems
    assert tokenize("Naïve café 日本語") == ["na", "ve", "caf"]  # non-ASCII is dropped, not transliterated


def test_chunks_match_golden():
    assert len(EMB["chunk_embeddings"]) == 18
    for entry in EMB["chunk_embeddings"]:
        text = TEXTS[(entry["document"], entry["chunk_index"])]
        for e in entry["embeddings"]:
            close(embed_text(text, e["model"]), e["vector"])
            assert len(e["vector"]) == e["dims"]


def test_questions_and_probes_match_golden():
    for q in EMB["question_embeddings"]:
        for e in q["embeddings"]:
            close(embed_text(q["question"], e["model"]), e["vector"])
    for p in EMB["probes"]:
        for e in p["embeddings"]:
            close(embed_text(p["text"], e["model"]), e["vector"])


def test_question_ranking_scores_match_golden():
    q_text = {q["id"]: q["question"] for q in EMB["question_embeddings"]}
    corpus = [(k, embed_text(t, "semantic-minilm")) for k, t in TEXTS.items()]
    for case in METRICS["question_cases"]:
        qv = embed_text(q_text[case["id"]], "semantic-minilm")
        ranked = sorted(((cosine(qv, v), k) for k, v in corpus), key=lambda r: -r[0])[: case["k"]]  # stable sort
        got = [(k[0], k[1]) for _, k in ranked]
        want = [(r["document_name"], r["chunk_index"]) for r in case["retrieved"]]
        assert got == want, case["id"]
        for (score, _), r in zip(ranked, case["retrieved"]):
            assert score == pytest.approx(r["score"], abs=1e-9)
