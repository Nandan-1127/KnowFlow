"""conversations, messages and traces. The provider is httpx.MockTransport or unconfigured."""

import json
import uuid

import httpx
import pytest

from app.services import assistant
from app.services.llm.service import LLMClient
from tests.test_ingestion_api import TEXT, make_doc, wait_done
from tests.test_knowledge_api import new_kb, two_users, workspace_id
from tests.test_workspaces_api import sign_up

KEY = "sk-test-SECRET-123"


def use_llm(monkeypatch, key):
    """key "" -> unconfigured. Returns the list of request bodies the mock provider received."""
    sent = []

    def handler(request):
        sent.append(request.content.decode())
        content = json.dumps({"answer": "Passages are found first [1].", "citations": [1], "confidence": 0.8})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    def build(*_):
        url, model = ("https://llm.example/v1", "some-model") if key else ("", "")
        return LLMClient(url, key, model, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(LLMClient, "from_settings", build)
    return sent


async def setup_chat(client, headers, **config):
    kb = (await new_kb(client, headers, embedding_model="hashed-128", chunk_size=300, chunk_overlap=30)).json()
    _, doc_id = await make_doc(client, headers, kb["id"], "guide.txt", TEXT.encode(), "text/plain")
    assert (await wait_done(client, headers, kb["id"], doc_id))["status"] == "ready"
    ws = await workspace_id(client, headers)
    body = {"workspace_id": ws, "knowledge_base_id": kb["id"], "config": config}
    response = await client.post("/conversations", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return ws, response.json()


async def ask(client, headers, conversation, question, **extra):
    url = f"/conversations/{conversation['id']}/messages"
    return await client.post(url, headers=headers, json={"question": question, **extra})


@pytest.mark.parametrize("key", [KEY, ""])
async def test_message_flow_with_and_without_a_key(client, storage_dir, monkeypatch, key):
    sent = use_llm(monkeypatch, key)
    _, headers = await sign_up(client, "a@example.com")
    ws, conversation = await setup_chat(client, headers)
    assert conversation["config"]["embedding_model"] == "hashed-128"

    response = await ask(client, headers, conversation, "How does retrieval augmented generation answer?")
    assert response.status_code == 201, response.text
    answer = response.json()["assistant_message"]
    assert answer["citations"] and answer["latency_ms"] >= 0 and answer["trace_id"] == response.json()["trace_id"]
    first = answer["evidence"][0]
    assert first["document_name"] == "guide.txt" and first["chunk_id"] and "text" not in first
    assert len(first["snippet"]) <= 240 and first["rerank_score"] is not None and first["page"] == 1
    assert len(sent) == (1 if key else 0)

    listed = (await client.get(f"/workspaces/{ws}/traces", headers=headers, params={"kind": "assistant"})).json()
    assert [t["id"] for t in listed] == [answer["trace_id"]]
    trace = listed[0]
    assert trace["status"] == ("ok" if key else "warning")
    assert trace["models"]["llm_used"] is bool(key) and trace["models"]["rerank"] == "heuristic-rerank"
    assert trace["models"]["llm_fallback_reason"] == ("none" if key else "not_configured")
    assert {"retrieve", "rerank", "assess", "generate", "finalize"} <= {n["id"] for n in trace["nodes"]}
    assert all(isinstance(n["duration_ms"], int) and n["duration_ms"] >= 0 for n in trace["nodes"])
    stored = json.dumps(trace)
    assert KEY not in stored and "Paragraph 1 adds more words" not in stored
    assert KEY not in response.text

    detail = (await client.get(f"/conversations/{conversation['id']}", headers=headers)).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["conversation"]["message_count"] == 2 and detail["conversation"]["last_message_at"]
    assert detail["conversation"]["title"].startswith("How does retrieval") and detail["kb"]
    one = (await client.get(f"/traces/{trace['id']}", headers=headers)).json()
    assert one["trace"]["id"] == trace["id"] and one["kb"]["id"] == conversation["knowledge_base_id"]


async def test_follow_up_retry_stats_filters_and_delete(client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, conversation = await setup_chat(client, headers)

    await ask(client, headers, conversation, "How does retrieval augmented generation work?")
    follow = (await ask(client, headers, conversation, "and caching?")).json()["assistant_message"]["analysis"]
    assert follow["rewritten"] and "retrieval augmented generation" in follow["query"]
    assert follow["original_query"] == "and caching?"

    retried = (await ask(client, headers, conversation, "zebra quantum harpsichord nebula volcano")).json()
    trace = (await client.get(f"/traces/{retried['trace_id']}", headers=headers)).json()["trace"]
    ids = [n["id"] for n in trace["nodes"]]
    assert trace["retries"] >= 1 and any(i.startswith("rewrite_retry") for i in ids), ids
    assert any(i.startswith("retrieve_retry") for i in ids), ids

    base = f"/workspaces/{ws}/traces"
    stats = (await client.get(f"{base}/stats", headers=headers)).json()
    assert stats["total"] == 3 and stats["warnings"] == 3 and stats["errors"] == 0 and stats["retries"] >= 1
    page = (await client.get(base, headers=headers, params={"limit": 1, "offset": 1})).json()
    assert len(page) == 1 and page[0]["id"] != retried["trace_id"]
    assert (await client.get(base, headers=headers, params={"status": "ok"})).json() == []
    assert (await client.get(base, headers=headers, params={"limit": 101})).status_code == 422

    assert (await client.delete(f"/conversations/{conversation['id']}", headers=headers)).json() == {"ok": True}
    assert (await client.get(f"/conversations/{conversation['id']}", headers=headers)).status_code == 404
    assert (await client.get(f"/workspaces/{ws}/conversations", headers=headers)).json() == []
    async with client.sessions() as s:  # the cascade removed the messages
        from sqlalchemy import text
        assert await s.scalar(text("SELECT count(*) FROM messages WHERE conversation_id = :c"),
                              {"c": uuid.UUID(conversation["id"])}) == 0


async def test_pipeline_failure_keeps_the_question_and_writes_an_error_trace(client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, conversation = await setup_chat(client, headers)

    async def broken(*_, **__):
        raise RuntimeError("boom with private detail")

    monkeypatch.setattr(assistant, "retrieve", broken)
    response = await ask(client, headers, conversation, "How does retrieval work?")
    assert response.status_code == 502 and "private detail" not in response.text
    traces = (await client.get(f"/workspaces/{ws}/traces", headers=headers, params={"status": "error"})).json()
    assert len(traces) == 1 and traces[0]["error"] == "Answer pipeline failed: RuntimeError"
    detail = (await client.get(f"/conversations/{conversation['id']}", headers=headers)).json()
    assert [m["role"] for m in detail["messages"]] == ["user"] and detail["conversation"]["message_count"] == 1


async def test_every_route_is_404_for_another_user(make_client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    (a, _, ha), (b, _, hb) = await two_users(make_client)
    ws, conversation = await setup_chat(a, ha)
    trace_id = (await ask(a, ha, conversation, "How does retrieval work?")).json()["trace_id"]
    mine = await workspace_id(b, hb)
    cid = conversation["id"]
    calls = [
        ("GET", f"/workspaces/{ws}/conversations", None),
        ("POST", "/conversations", {"workspace_id": ws, "knowledge_base_id": conversation["knowledge_base_id"]}),
        ("POST", "/conversations", {"workspace_id": mine, "knowledge_base_id": conversation["knowledge_base_id"]}),
        ("GET", f"/conversations/{cid}", None),
        ("DELETE", f"/conversations/{cid}", None),
        ("POST", f"/conversations/{cid}/messages", {"question": "hello there"}),
        ("GET", f"/workspaces/{ws}/traces", None),
        ("GET", f"/workspaces/{ws}/traces/stats", None),
        ("GET", f"/traces/{trace_id}", None),
    ]
    for method, url, body in calls:
        response = await b.request(method, url, headers=hb, json=body)
        assert response.status_code == 404, (method, url, response.status_code)
    assert (await a.get(f"/conversations/{cid}", headers=ha)).json()["conversation"]["message_count"] == 2


async def test_unknown_or_unsupported_config_is_rejected(client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    _, conversation = await setup_chat(client, headers)
    for config in ({"api_key": "x"}, {"chunking_strategy": "fixed"}, {"top_k": 0}):
        assert (await ask(client, headers, conversation, "hello there", config=config)).status_code == 422
