"""The answer service with the real LLMClient on a mocked transport. No network, no database, no real key."""

import json
import logging

import httpx
import pytest

from app.core.config import get_settings
from app.services.llm.provider import LLMClient
from app.services.llm.service import FALLBACK_REASONS, generate_answer, trace_fields

KEY = "sk-TEST-SECRET-0123456789"
EVIDENCE = [
    {"chunk_id": "c1", "document_name": "Returns.pdf", "page": 2, "text": "Returns are accepted within 30 days. Keep the receipt."},
    {"chunk_id": "c2", "document_name": "Shipping.docx", "section": "Speed", "text": "Shipping takes 3 days."},
]
Q = "How long do I have to return an item?"


def completion(content: str, model="served-model") -> httpx.Response:
    return httpx.Response(200, json={"model": model, "choices": [{"message": {"content": content}}],
                                     "usage": {"total_tokens": 12}})


def good(citations=(1,)) -> httpx.Response:
    return completion(json.dumps({"answer": "30 days [1].", "citations": list(citations), "confidence": 0.9}))


class Net:
    def __init__(self, *script):
        self.script, self.requests = list(script), []

    def client(self, key=KEY, **kw) -> LLMClient:
        async def nosleep(_):
            return None

        def handler(request):
            self.requests.append(request)
            item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
            if isinstance(item, Exception):
                raise item
            return item
        return LLMClient("https://llm.example/v1", key, "some-model", transport=httpx.MockTransport(handler),
                         sleep=nosleep, max_retries=kw.pop("max_retries", 2), **kw)


async def test_configured_and_good():
    net = Net(good())
    r = await generate_answer(Q, EVIDENCE, net.client())
    assert (r.used_llm, r.fallback_reason, r.citations, r.dropped_citations) == (True, "none", [1], 0)
    assert r.answer == "30 days [1]." and r.model == "served-model" and r.grounded and r.confidence == 0.9
    assert isinstance(r.generation_ms, int) and r.generation_ms >= 0
    t = trace_fields(r)
    assert t["status"] == "ok" and t["error"] is None and t["generation_ms"] == r.generation_ms
    assert t["models"] == {"llm": "served-model", "llm_used": True, "llm_fallback_reason": "none"}
    assert r.as_graph_output()["used_fallback"] is False


async def test_key_removed_gives_extractive_answer_and_warning_without_any_request():
    net = Net(good())
    r = await generate_answer(Q, EVIDENCE, net.client(key=""))
    assert net.requests == []
    assert (r.used_llm, r.fallback_reason, r.model, r.citations) == (False, "not_configured", None, [1, 2])
    assert "No language model is configured" in r.answer and "Returns are accepted within 30 days." in r.answer
    t = trace_fields(r)
    assert t["status"] == "warning" and "not_configured" in t["error"] and t["models"]["llm"] is None
    assert r.as_graph_output()["used_fallback"] is True


async def test_rate_limited_forever_falls_back_with_reason():
    net = Net(httpx.Response(429, json={"error": {"message": "quota"}}))
    r = await generate_answer(Q, EVIDENCE, net.client(max_retries=2))
    assert len(net.requests) == 3
    assert (r.used_llm, r.fallback_reason) == (False, "rate_limited") and r.citations == [1, 2]
    assert trace_fields(r)["status"] == "warning" and "rate_limited" in trace_fields(r)["error"]


async def test_bad_json_twice_falls_back():
    net = Net(completion("not json"), completion("still not json"))
    r = await generate_answer(Q, EVIDENCE, net.client())
    assert len(net.requests) == 2 and (r.used_llm, r.fallback_reason) == (False, "bad_output")
    assert "unusable answer" in r.answer


async def test_bad_json_then_repaired_is_still_an_llm_answer():
    net = Net(completion("hm"), good())
    r = await generate_answer(Q, EVIDENCE, net.client())
    assert r.used_llm and r.fallback_reason == "none" and len(net.requests) == 2


async def test_invalid_citations_are_dropped_and_ungrounded_is_flagged():
    r = await generate_answer(Q, EVIDENCE, Net(good([1, 5, 9])).client())
    assert r.used_llm and r.citations == [1] and r.dropped_citations == 2 and r.grounded
    r = await generate_answer(Q, EVIDENCE, Net(good([8])).client())
    assert r.used_llm and r.citations == [] and r.dropped_citations == 1 and not r.grounded
    assert trace_fields(r)["status"] == "ok"  # ungrounded is reported in `grounded`, not as a fallback


@pytest.mark.parametrize("response, reason", [
    (httpx.Response(401, json={"error": {"message": "bad key"}}), "auth_failed"),
    (httpx.Response(403, json={}), "auth_failed"),
    (httpx.ReadTimeout("slow"), "timeout"),
    (httpx.Response(503, json={}), "provider_error"),
    (httpx.Response(400, json={"error": {"message": "unknown model"}}), "provider_error"),
    (httpx.ConnectError("refused"), "provider_error"),
    (httpx.Response(200, content=b"<html>"), "bad_output"),
])
async def test_every_failure_maps_to_a_reason_and_never_raises(response, reason):
    r = await generate_answer(Q, EVIDENCE, Net(response).client(max_retries=1))
    assert (r.used_llm, r.fallback_reason) == (False, reason) and reason in FALLBACK_REASONS
    assert r.answer and r.citations == [1, 2] and trace_fields(r)["status"] == "warning"


async def test_no_evidence_fallback_has_no_citations():
    r = await generate_answer(Q, [], Net(httpx.Response(503, json={})).client(max_retries=0))
    assert r.citations == [] and not r.grounded and "could not retrieve any evidence" in r.answer


async def test_unexpected_exception_in_a_provider_object_does_not_escape(caplog):
    class Broken:
        async def complete(self, messages, *, max_tokens=None):
            raise RuntimeError(f"boom {KEY}")

    caplog.set_level(logging.DEBUG)
    r = await generate_answer(Q, EVIDENCE, Broken())
    assert (r.used_llm, r.fallback_reason) == (False, "provider_error")
    assert all(KEY not in rec.getMessage() for rec in caplog.records)


async def test_provider_receives_only_the_question_and_the_chunks():
    net = Net(good())
    evidence = [{**EVIDENCE[0], "workspace_id": "WS-SECRET", "owner_email": "me@example.com", "score": 0.7777,
                 "user_id": "U-1"}, EVIDENCE[1]]
    await generate_answer(Q, evidence, net.client())
    request = net.requests[0]
    body = json.loads(request.content)
    assert set(body) == {"model", "messages", "max_tokens"} and [m["role"] for m in body["messages"]] == ["system", "user"]
    sent = request.content.decode()
    for leaked in ("WS-SECRET", "me@example.com", "0.7777", "U-1", KEY):
        assert leaked not in sent
    user = body["messages"][1]["content"]
    assert user.startswith(f"QUESTION: {Q}\n\nDOCUMENTS:\n") and "Returns are accepted" in user and "Shipping takes" in user
    assert request.headers["authorization"] == f"Bearer {KEY}"  # the key travels only in the header


async def test_default_provider_from_settings_with_no_env_is_not_configured(monkeypatch):
    for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.setenv(name, "")
    get_settings.cache_clear()
    try:
        r = await generate_answer(Q, EVIDENCE)
    finally:
        get_settings.cache_clear()
    assert (r.used_llm, r.fallback_reason) == (False, "not_configured")
