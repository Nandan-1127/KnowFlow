"""Parity of the query nodes with fixtures/golden/graph_golden.json (from the legacy JS). No database."""

import json
from pathlib import Path

import pytest

from app.services.graph.nodes_query import classify_query, decompose_query, rewrite_follow_up

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def _load(path: str) -> list[dict]:
    return json.loads((FIXTURES / path).read_text(encoding="utf-8"))["cases"]


GOLDEN = _load("golden/graph_golden.json")
INPUTS = {c["id"]: c for c in _load("graph/scripted_retrieval.json")}


def test_golden_has_the_20_queries():
    assert len(GOLDEN) == 20 and {c["id"] for c in GOLDEN} == set(INPUTS)


@pytest.mark.parametrize("gold", GOLDEN, ids=lambda c: c["id"])
def test_matches_golden(gold):
    entry = INPUTS[gold["id"]]
    transforms = entry["config"].get("query_transform") is not False  # orchestrate's gate
    rewrite = rewrite_follow_up(entry["query"], entry["history"]) if transforms else None
    query = rewrite or entry["query"]
    classification = classify_query(query)
    subqueries = decompose_query(query) if transforms and classification["route"] == "decompose" else []

    assert rewrite == gold["follow_up_rewrite"]
    assert (rewrite is not None) == gold["rewritten"]
    assert classification == gold["classification"]
    assert subqueries == gold["subqueries"]
