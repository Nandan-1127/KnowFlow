"""Paraphrase fixture: a refund passage that shares no key vocabulary with "how do I get my money back".
No database. Test B needs the real models: RUN_MODEL_TESTS=1."""

import os

import pytest

from app.services.rag.embeddings import EmbeddingRegistry
from scripts.benchmark_embeddings import load_fixture, rank

QUESTION = "how do I get my money back"
REFUND = "p08"


def _top3(model_id: str) -> list[str]:
    chunks, questions = load_fixture()
    assert any(q["question"] == QUESTION and q["relevant"] == [REFUND] for q in questions)
    registry = EmbeddingRegistry()
    ids = list(chunks)
    vectors = registry.embed_documents(model_id, [chunks[i] for i in ids]).vectors
    try:
        return rank(registry.embed_query(model_id, QUESTION).vector, ids, vectors)[:3]
    finally:
        registry.unload()


def test_labels_point_at_existing_chunks():
    chunks, questions = load_fixture()
    assert len(chunks) == 10 and len(questions) == 6
    assert all(set(q["relevant"]) <= set(chunks) for q in questions)


def test_a_hashed_misses_the_paraphrased_refund_passage():
    assert REFUND not in _top3("hashed-128")


@pytest.mark.models
@pytest.mark.skipif(os.environ.get("RUN_MODEL_TESTS") != "1", reason="set RUN_MODEL_TESTS=1 to load real models")
@pytest.mark.parametrize("model_id", ["semantic-minilm", "semantic-bge"])
def test_b_semantic_finds_the_paraphrased_refund_passage(model_id):
    assert REFUND in _top3(model_id)
