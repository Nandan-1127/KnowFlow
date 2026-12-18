"""Document-level labels count each labelled document once (13c), so no metric can exceed 1. No database."""

import uuid
from types import SimpleNamespace

from app.services.evaluation.runner import _relevance
from app.services.rag.metrics import KEYS, compute_metrics

DOC, OTHER, THIRD = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def _rows(*documents):
    return [SimpleNamespace(chunk_id=uuid.uuid4(), document_id=d) for d in documents]


def _labels(level, relevant):
    return SimpleNamespace(level=level, relevant=set(relevant))


def test_three_chunks_of_one_labelled_document_count_once():
    rows = _rows(DOC, DOC, OTHER, DOC, THIRD)
    flags = _relevance(rows, _labels("document", [DOC]))
    assert flags == [True, False, False, False, False]
    metrics = compute_metrics(flags, 1, 5)
    assert all(0 <= metrics[key] <= 1 for key in KEYS)
    assert (metrics["precision_at_k"], metrics["recall_at_k"], metrics["map"], metrics["ndcg_at_k"]) == (0.2, 1, 1, 1)


def test_the_best_ranked_chunk_is_the_hit_for_each_document():
    flags = _relevance(_rows(OTHER, DOC, DOC, THIRD, THIRD), _labels("document", [DOC, THIRD]))
    assert flags == [False, True, False, True, False]
    assert all(0 <= value <= 1 for value in compute_metrics(flags, 2, 5).values())


def test_chunk_level_is_unchanged():
    rows = _rows(DOC, DOC, DOC)
    assert _relevance(rows, _labels("chunk", [rows[0].chunk_id, rows[2].chunk_id])) == [True, False, True]
