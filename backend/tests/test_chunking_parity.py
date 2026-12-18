"""Parity of app.services.ingestion.chunking with the legacy JS chunker, via fixtures/golden/chunking.json.

Pure functions only: no database, no network. Compares text (boundaries), page, section,
chunk_index, char_count, token_count and the stats block.
"""

import hashlib
import json
from pathlib import Path

import pytest

from app.services.ingestion.chunking import (
    MAX_CHUNKS_PER_DOCUMENT,
    apply_chunk_cap,
    chunk_document,
    chunk_stats,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
GOLDEN = json.loads((FIXTURES / "golden" / "chunking.json").read_text(encoding="utf-8"))
INPUTS = {d["name"]: d for d in json.loads((FIXTURES / "inputs" / "documents.json").read_text(encoding="utf-8"))}


def _lone_to_fffd(s: str) -> str:
    # golden JSON may carry a lone surrogate; the port stores U+FFFD instead.
    return "".join("�" if 0xD800 <= ord(c) <= 0xDFFF else c for c in s)


def _load_input(document: str) -> str:
    meta = INPUTS[document]
    return (FIXTURES / "inputs" / meta["path"]).read_text(encoding="utf-8")


def _compare(expected: list[dict], actual: list[dict]) -> None:
    assert len(actual) == len(expected)
    for want, got in zip(expected, actual):
        assert got["chunk_index"] == want["chunk_index"]
        assert got["page"] == want["page"]
        assert got["section"] == _lone_to_fffd(want["section"])
        assert got["text"] == _lone_to_fffd(want["text"]), f"chunk {want['chunk_index']} text differs"
        assert got["char_count"] == want["char_count"]
        assert got["token_count"] == want["token_count"]


CASES = [(d["document"], d["config_label"], d["config"], d) for d in GOLDEN["documents"]]


@pytest.mark.parametrize("document,label,config,entry", CASES, ids=[f"{c[0]}-{c[1]}-{c[2]['chunking_strategy']}" for c in CASES])
def test_sample_text_matches_golden(document, label, config, entry):
    text = _load_input(document)
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == entry["input_sha256"], "input differs from golden source"
    chunks = chunk_document(text, config)
    _compare(entry["chunks"], chunks)
    assert chunk_stats(chunks) == entry["stats"]


@pytest.mark.parametrize("edge", GOLDEN["edge_cases"], ids=[e["id"] for e in GOLDEN["edge_cases"]])
def test_edge_cases_match_golden(edge):
    for run in edge["runs"]:
        _compare(run["chunks"], chunk_document(edge["input_text"], run["config"]))


def test_config_clamping():
    # fixtures/golden "clamping" lists configs and counts but not the input text they ran on,
    # so counts cannot be compared; instead each clamped config must equal its clamped form.
    text = _load_input("rag-basics.txt")
    base = {"chunking_strategy": "recursive"}
    pairs = [
        ({"chunk_size": 50, "chunk_overlap": 999}, {"chunk_size": 200, "chunk_overlap": 100}),
        ({"chunk_size": 99999, "chunk_overlap": -5}, {"chunk_size": 4000, "chunk_overlap": 0}),
        ({"chunk_size": "not-a-number", "chunk_overlap": "x"}, {"chunk_size": 800, "chunk_overlap": 0}),
    ]
    assert len(pairs) == len(GOLDEN["clamping"])
    for raw, clamped in pairs:
        assert chunk_document(text, {**base, **raw}) == chunk_document(text, {**base, **clamped})


def test_cap_reports_dropped():
    chunks = chunk_document("word. " * 12000, {"chunking_strategy": "fixed", "chunk_size": 200})
    assert len(chunks) > MAX_CHUNKS_PER_DOCUMENT
    capped = apply_chunk_cap(chunks)
    assert len(capped.chunks) == 300 and capped.total == len(chunks) and capped.dropped == len(chunks) - 300
    assert apply_chunk_cap(chunks[:5]).dropped == 0


def test_utf16_units_and_split_surrogate():
    # JS "😀".length == 2: size/char_count count UTF-16 units; a cut through a pair -> U+FFFD.
    one = chunk_document("😀" * 10, {"chunking_strategy": "fixed"})
    assert one[0]["char_count"] == 20 and one[0]["text"] == "😀" * 10
    cut = chunk_document("😀" * 201, {"chunking_strategy": "fixed", "chunk_size": 200, "chunk_overlap": 1})
    assert any("�" in c["text"] for c in cut)
    assert all(not any(0xD800 <= ord(ch) <= 0xDFFF for ch in c["text"]) for c in cut)
