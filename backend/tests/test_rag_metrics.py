"""Retrieval metrics parity with fixtures/golden/metrics.json: every value identical. No database."""

import json
from pathlib import Path

from app.services.rag.metrics import aggregate_metrics, compute_metrics

GOLDEN = json.loads((Path(__file__).resolve().parents[2] / "fixtures" / "golden" / "metrics.json").read_text(encoding="utf-8"))


def test_synthetic_cases_identical():
    assert len(GOLDEN["synthetic_cases"]) == 11
    for case in GOLDEN["synthetic_cases"]:
        i = case["input"]
        assert compute_metrics(i["relevance"], i["total_relevant"], i["k"]) == case["metrics"], case["id"]


def test_question_cases_identical():
    for case in GOLDEN["question_cases"]:
        labels = case["relevant_documents"]
        if case["metrics"] is None:
            assert not labels
            continue
        # app rule: relevant when the lower-cased document name contains a label or vice versa
        relevance = [
            any(lb in r["document_name"].lower() or r["document_name"].lower() in lb for lb in labels)
            for r in case["retrieved"]
        ]
        assert compute_metrics(relevance, len(labels), case["k"]) == case["metrics"], case["id"]


def test_edge_cases_by_hand():
    assert compute_metrics([], 2, 6) == {"precision_at_k": 0, "recall_at_k": 0, "map": 0, "mrr": 0, "ndcg_at_k": 0}
    assert compute_metrics([True, False], 0, 5)["recall_at_k"] == 0  # empty relevant set
    assert compute_metrics([True, False], 1, 10)["precision_at_k"] == 0.5  # K larger than results: divides by 2
    assert aggregate_metrics([]) == {"precision_at_k": 0, "recall_at_k": 0, "map": 0, "mrr": 0, "ndcg_at_k": 0, "questions": 0}
    rows = [compute_metrics([True], 1, 1), compute_metrics([False], 1, 1)]
    assert aggregate_metrics(rows)["mrr"] == 0.5 and aggregate_metrics(rows)["questions"] == 2
