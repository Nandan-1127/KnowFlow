"""write_trace: status rules and secret/text cleaning. `_clean` is pure; write_trace uses the Postgres `session` fixture."""

from types import SimpleNamespace

import pytest
from pydantic import SecretStr

import app.services.traces as traces_module
from app.services.llm.service import GenerationResult
from app.services.traces import FORBIDDEN_KEYS, _clean, write_trace
from tests.conftest import make_tenant

SECRET = "sk-test-secret-123"


def _llm(used, reason="none"):
    return GenerationResult(answer="a", citations=[1], used_llm=used, fallback_reason=reason, generation_ms=7,
                            model="m1" if used else None, dropped_citations=0)


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setattr(traces_module, "get_settings", lambda: SimpleNamespace(llm_api_key=SecretStr(SECRET)))


def test_clean_drops_forbidden_keys_at_every_depth_and_redacts_the_key():
    dirty = {"Text": "chunk body", "ok": f"token {SECRET}", "nested": [{"snippet": "s", "keep": 1, "msg": SECRET}],
             "tuple": (f"{SECRET}!", {"API_KEY": "x"}), "n": 3, "none": None}
    clean = _clean(dirty, SECRET)
    assert clean == {"ok": "token [redacted]", "nested": [{"keep": 1, "msg": "[redacted]"}],
                     "tuple": ["[redacted]!", {}], "n": 3, "none": None}
    assert {"text", "snippet", "evidence", "candidates", "api_key", "llm_api_key", "authorization"} == FORBIDDEN_KEYS


def test_clean_with_no_secret_changes_no_strings():
    assert _clean({"a": "b"}, "") == {"a": "b"}


async def test_plain_trace_is_ok_and_defaults_are_zero(session):
    _, _, scope = await make_tenant(session)
    trace = await write_trace(session, scope, kind="assistant", query="q")
    assert trace.status == "ok" and trace.error is None
    assert (trace.total_ms, trace.retrieval_ms, trace.rerank_ms, trace.generation_ms, trace.retries) == (0, 0, 0, 0, 0)


async def test_errored_node_makes_the_trace_an_error_with_that_nodes_detail(session):
    _, _, scope = await make_tenant(session)
    nodes = [{"id": "a", "status": "ok"}, {"id": "b", "status": "error", "detail": "retrieval blew up"}]
    trace = await write_trace(session, scope, kind="studio", query="q", nodes=nodes)
    assert trace.status == "error" and trace.error == "retrieval blew up"


async def test_explicit_error_wins_over_node_detail(session):
    _, _, scope = await make_tenant(session)
    nodes = [{"id": "b", "status": "error", "detail": "node detail"}]
    trace = await write_trace(session, scope, kind="evaluation", query="q", nodes=nodes, error="top level")
    assert trace.status == "error" and trace.error == "top level"


async def test_llm_fallback_is_a_warning_and_llm_answer_is_ok(session):
    _, _, scope = await make_tenant(session)
    warn = await write_trace(session, scope, kind="assistant", query="q", llm=_llm(False, "no_key"))
    assert warn.status == "warning" and warn.error == "LLM fallback used: no_key"
    assert warn.models["llm_fallback_reason"] == "no_key" and warn.generation_ms == 7
    ok = await write_trace(session, scope, kind="assistant", query="q", llm=_llm(True))
    assert ok.status == "ok" and ok.error is None and ok.models["llm"] == "m1"


async def test_error_beats_a_warning_from_the_llm(session):
    _, _, scope = await make_tenant(session)
    trace = await write_trace(session, scope, kind="assistant", query="q", llm=_llm(False, "timeout"), error="boom")
    assert trace.status == "error" and trace.error == "boom"


async def test_stored_trace_has_no_key_and_no_chunk_text(session):
    _, _, scope = await make_tenant(session)
    trace = await write_trace(
        session, scope, kind="assistant", query=f"why {SECRET}", error=f"failed with {SECRET}",
        nodes=[{"id": "r", "status": "ok", "text": "chunk body", "detail": f"key {SECRET}"}],
        config={"llm_api_key": SECRET, "top_k": 5}, models={"embedding": "hashed-128", "evidence": ["x"]},
        classification={"candidates": ["x"], "type": "factual"}, subqueries=[f"sub {SECRET}"])
    stored = repr((trace.query, trace.error, trace.nodes, trace.config, trace.models, trace.classification, trace.subqueries))
    assert SECRET not in stored and "chunk body" not in stored
    assert trace.config == {"top_k": 5} and trace.models == {"embedding": "hashed-128"}
    assert trace.classification == {"type": "factual"}
