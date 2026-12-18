"""datasets, chunk-level labels, evaluation runs. The provider is httpx.MockTransport or unconfigured."""

import json
import uuid

import httpx

from app.repositories.chunks import ChunkRepository
from app.repositories.scope import open_scope
from app.services.evaluation.labels import text_hash
from app.services.llm.provider import LLMClient
from tests.test_ingestion_api import TEXT, make_doc, wait_done
from tests.test_knowledge_api import new_kb, two_users, workspace_id
from tests.test_workspaces_api import sign_up

KEY = "sk-test-SECRET-123"
OTHER = "\n\n".join(f"Cooking notes {i}:\n\nBoil water, add salt, then pasta. Stir the pot gently. Step {i}." for i in range(1, 7))


def use_llm(monkeypatch, key, reply=None, status=200):
    """key "" -> unconfigured. Returns the list of request bodies the mock provider received."""
    sent = []

    def handler(request):
        sent.append(request.content.decode())
        content = reply or json.dumps({"answer": "Passages first.", "score": 4, "reason": "close"})
        return httpx.Response(status, json={"choices": [{"message": {"content": content}}]})

    def build(*_):
        url, model = ("https://llm.example/v1", "some-model") if key else ("", "")
        return LLMClient(url, key, model, max_retries=0, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(LLMClient, "from_settings", build)
    return sent


async def setup(client, headers):
    kb = (await new_kb(client, headers, embedding_model="hashed-128", chunk_size=300, chunk_overlap=30)).json()
    docs = {}
    for name, text in (("guide.txt", TEXT), ("cooking.txt", OTHER)):
        _, doc_id = await make_doc(client, headers, kb["id"], name, text.encode(), "text/plain")
        assert (await wait_done(client, headers, kb["id"], doc_id))["status"] == "ready"
        docs[name] = doc_id
    chunks = {name: (await client.get(f"/knowledge-bases/{kb['id']}/chunks", headers=headers,
                                      params={"document_id": doc_id, "limit": 200})).json()["items"]
              for name, doc_id in docs.items()}
    return await workspace_id(client, headers), kb, docs, chunks


def label(chunk):
    return {"chunk_id": chunk["id"], "document_id": chunk["document_id"], "chunk_index": chunk["chunk_index"]}


async def make_dataset(client, headers, ws, kb, questions, name="Set"):
    body = {"workspace_id": ws, "knowledge_base_id": kb["id"], "name": name, "questions": questions}
    return await client.post("/datasets", headers=headers, json=body)


QUESTION = "How does retrieval augmented generation find passages first?"


async def test_document_level_run_is_by_id_and_unlabelled_is_not_scored(client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, kb, docs, _ = await setup(client, headers)
    created = await make_dataset(client, headers, ws, kb, [
        {"question": QUESTION, "relevant_documents": [docs["guide.txt"]]},
        {"question": "Boil water add salt then pasta", "relevant_documents": [docs["cooking.txt"]]},
        {"question": "No labels at all"}])
    assert created.status_code == 201, created.text
    dataset = created.json()
    assert all(q["id"] for q in dataset["questions"])

    run = await client.post(f"/datasets/{dataset['id']}/runs", headers=headers,
                            json={"name": "doc run", "config": {"top_k": 5, "retrieval_method": "bm25"}})
    assert run.status_code == 201, run.text
    body = run.json()
    m = body["metrics"]
    assert body["status"] == "complete" and m["label_level"] == "document" and m["stale_labels"] == 0
    assert m["questions"] == 2 and m["unlabelled"] == 1 and m["document_level_questions"] == 2 and m["k"] == 5
    assert m["precision_at_k"] == 0.2 and m["recall_at_k"] == 1 and m["ndcg_at_k"] == 1 and m["mrr"] == 1  # one hit per document
    assert sum(r["relevant"] for r in body["per_question"][0]["retrieved"]) == 1
    first, second, third = body["per_question"]
    assert first["label_level"] == "document" and first["status"] == "scored"
    assert all(r["document_id"] == docs["guide.txt"] for r in first["retrieved"][:3])
    assert second["retrieved"][0]["document_id"] == docs["cooking.txt"]
    assert third["status"] == "unlabelled" and third["metrics"] is None and third["retrieved"] == []
    assert body["config"]["retrieval_method"] == "bm25" and body["config"]["embedding_model"] == "hashed-128"
    assert body["llm_eval"] is False and body["chunk_source"] == "indexed" and body["chunk_count"] > 3
    assert "text" not in json.dumps(body["per_question"]).replace("expected_answer", "")


async def test_name_substring_no_longer_matches(client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, kb, _, _ = await setup(client, headers)
    bad = await make_dataset(client, headers, ws, kb, [{"question": QUESTION, "relevant_documents": ["guide"]}])
    assert bad.status_code == 422  # a name is not a document id


async def test_chunk_level_run(client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, kb, docs, chunks = await setup(client, headers)
    target = chunks["guide.txt"][0]
    created = await make_dataset(client, headers, ws, kb, [
        {"question": QUESTION, "relevant_documents": [docs["guide.txt"]], "relevant_chunks": [label(target)]},
        {"question": "Boil water add salt then pasta", "relevant_documents": [docs["cooking.txt"]]}])
    assert created.status_code == 201, created.text
    stored = created.json()["questions"][0]["relevant_chunks"][0]
    assert stored["text_hash"] == text_hash(target["text"])  # filled in by the server

    body = (await client.post(f"/datasets/{created.json()['id']}/runs", headers=headers,
                              json={"config": {"top_k": 8, "retrieval_method": "bm25", "rerank": False}})).json()
    m = body["metrics"]
    assert m["label_level"] == "mixed" and m["chunk_level_questions"] == 1 and m["document_level_questions"] == 1
    assert any("not directly comparable" in w for w in m["warnings"])
    chunk_q = body["per_question"][0]
    assert chunk_q["label_level"] == "chunk" and chunk_q["total_relevant"] == 1
    assert sum(r["relevant"] for r in chunk_q["retrieved"]) <= 1  # only the labelled chunk, not its whole document
    assert chunk_q["metrics"]["ndcg_at_k"] <= 1
    assert body["per_question"][1]["label_level"] == "document"


async def test_reanchor_after_reprocess_and_stale_when_text_changed(client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    user_id, headers = await sign_up(client, "a@example.com")
    ws, kb, docs, chunks = await setup(client, headers)
    keep, change = chunks["guide.txt"][1], chunks["guide.txt"][2]
    dataset = (await make_dataset(client, headers, ws, kb, [
        {"question": QUESTION, "relevant_chunks": [label(keep)]},
        {"question": "Paragraph two words", "relevant_chunks": [label(change)]}])).json()

    # reprocess: same document id and chunk_index, NEW chunk ids
    assert (await client.post(f"/documents/{docs['guide.txt']}/reprocess", headers=headers)).status_code == 202
    assert (await wait_done(client, headers, kb["id"], docs["guide.txt"]))["status"] == "ready"
    fresh = (await client.get(f"/knowledge-bases/{kb['id']}/chunks", headers=headers,
                              params={"document_id": docs["guide.txt"], "limit": 200})).json()["items"]
    assert {c["id"] for c in fresh}.isdisjoint({c["id"] for c in chunks["guide.txt"]})

    run = (await client.post(f"/datasets/{dataset['id']}/runs", headers=headers,
                             json={"config": {"top_k": 5, "retrieval_method": "bm25"}})).json()
    assert run["metrics"]["reanchored_labels"] == 2 and run["metrics"]["stale_labels"] == 0
    assert [q["status"] for q in run["per_question"]] == ["scored", "scored"]
    assert all(q["reanchored_labels"] == 1 for q in run["per_question"])

    # now the text of one chunk changes: id and position no longer match its hash -> stale, not zero
    target = next(c for c in fresh if c["chunk_index"] == change["chunk_index"])
    async with client.sessions() as s:
        scope = await open_scope(s, user_id, uuid.UUID(ws))
        await ChunkRepository(s, scope).update(uuid.UUID(target["id"]), text="Completely different words.")
        await s.commit()
    run = (await client.post(f"/datasets/{dataset['id']}/runs", headers=headers,
                             json={"config": {"top_k": 5, "retrieval_method": "bm25"}})).json()
    m = run["metrics"]
    assert m["stale_labels"] == 1 and m["questions"] == 1 and m["total_questions"] == 2
    assert any("stale labels" in w for w in m["warnings"])
    stale = run["per_question"][1]
    assert stale["status"] == "stale_labels" and stale["metrics"] is None and stale["stale_labels"] == 1
    assert stale["retrieved"] == [] and run["status"] == "complete"

    # a document that is deleted is stale at document level, and a run with nothing scorable has no averages
    only_doc = (await make_dataset(client, headers, ws, kb,
                                   [{"question": "Boil water", "relevant_documents": [docs["cooking.txt"]]}])).json()
    assert (await client.delete(f"/documents/{docs['cooking.txt']}", headers=headers)).status_code == 204
    empty = (await client.post(f"/datasets/{only_doc['id']}/runs", headers=headers, json={})).json()
    assert empty["status"] == "failed" and empty["metrics"]["stale_labels"] == 1
    assert empty["metrics"]["precision_at_k"] is None and empty["metrics"]["label_level"] == "none"


async def test_label_validation_is_422_and_never_names_ids(make_client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    (a, _, a_headers), (b, _, b_headers) = await two_users(make_client)
    ws_a, kb_a, docs_a, chunks_a = await setup(a, a_headers)
    ws_b, kb_b, docs_b, chunks_b = await setup(b, b_headers)

    async def post(questions):
        return await make_dataset(a, a_headers, ws_a, kb_a, questions)

    foreign = [
        [{"question": "q", "relevant_documents": [docs_b["guide.txt"]]}],
        [{"question": "q", "relevant_chunks": [label(chunks_b["guide.txt"][0])]}],
        [{"question": "q", "relevant_chunks": [{**label(chunks_a["guide.txt"][0]),
                                                "document_id": docs_a["cooking.txt"]}]}],  # wrong document
        [{"question": "q", "relevant_chunks": [{**label(chunks_a["guide.txt"][0]), "text_hash": "0" * 64}]}],
    ]
    for questions in foreign:
        r = await post(questions)
        assert r.status_code == 422, r.text
        for secret in (docs_b["guide.txt"], chunks_b["guide.txt"][0]["id"], docs_a["cooking.txt"]):
            assert secret not in r.text  # an id from another user (or any id) is never echoed back
    assert (await post([{"id": "x", "question": "a"}, {"id": "x", "question": "b"}])).status_code == 422
    # another user's knowledge base reads as missing
    r = await make_dataset(a, a_headers, ws_a, kb_b, [])
    assert r.status_code == 404
    ok = await post([{"question": "q", "relevant_chunks": [label(chunks_a["guide.txt"][0])]}])
    assert ok.status_code == 201


async def test_patch_and_delete_cascade(client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, kb, docs, chunks = await setup(client, headers)
    dataset = (await make_dataset(client, headers, ws, kb, [{"question": QUESTION}])).json()
    patched = await client.patch(f"/datasets/{dataset['id']}", headers=headers, json={
        "name": "Renamed", "questions": [{"question": QUESTION, "relevant_documents": [docs["guide.txt"]]}]})
    assert patched.status_code == 200 and patched.json()["name"] == "Renamed"
    assert (await client.patch(f"/datasets/{dataset['id']}", headers=headers,
                               json={"knowledge_base_id": kb["id"]})).status_code == 422
    assert (await client.patch(f"/datasets/{dataset['id']}", headers=headers,
                               json={"questions": [{"question": "q", "relevant_documents": [
                                   "00000000-0000-0000-0000-000000000000"]}]})).status_code == 422
    run = (await client.post(f"/datasets/{dataset['id']}/runs", headers=headers, json={})).json()
    detail = (await client.get(f"/datasets/{dataset['id']}", headers=headers)).json()
    assert [r["id"] for r in detail["runs"]] == [run["id"]] and detail["kb"]["id"] == kb["id"]
    assert [d["id"] for d in (await client.get(f"/workspaces/{ws}/datasets", headers=headers)).json()] == [dataset["id"]]
    assert (await client.delete(f"/runs/{run['id']}", headers=headers)).json() == {"ok": True}
    assert (await client.get(f"/datasets/{dataset['id']}", headers=headers)).json()["runs"] == []
    run = (await client.post(f"/datasets/{dataset['id']}/runs", headers=headers, json={})).json()
    assert (await client.delete(f"/datasets/{dataset['id']}", headers=headers)).json() == {"ok": True}
    assert (await client.get(f"/datasets/{dataset['id']}", headers=headers)).status_code == 404
    assert (await client.delete(f"/runs/{run['id']}", headers=headers)).status_code == 404  # went with the dataset


async def test_second_user_gets_404_everywhere(make_client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    (a, _, a_headers), (b, _, b_headers) = await two_users(make_client)
    ws, kb, docs, _ = await setup(a, a_headers)
    dataset = (await make_dataset(a, a_headers, ws, kb, [{"question": QUESTION, "relevant_documents": [docs["guide.txt"]]}])).json()
    run = (await a.post(f"/datasets/{dataset['id']}/runs", headers=a_headers, json={})).json()
    d = dataset["id"]
    for method, url, body in (
        ("get", f"/workspaces/{ws}/datasets", None), ("get", f"/datasets/{d}", None),
        ("patch", f"/datasets/{d}", {"name": "x"}), ("post", f"/datasets/{d}/runs", {}),
        ("delete", f"/runs/{run['id']}", None), ("delete", f"/datasets/{d}", None),
        ("post", "/datasets", {"workspace_id": ws, "knowledge_base_id": kb["id"], "name": "x"}),
    ):
        r = await getattr(b, method)(url, headers=b_headers, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (method, url, r.status_code)
    assert (await a.get(f"/datasets/{d}", headers=a_headers)).json()["runs"][0]["id"] == run["id"]  # untouched


async def test_run_stores_an_evaluation_trace(client, storage_dir, monkeypatch):
    use_llm(monkeypatch, KEY)
    _, headers = await sign_up(client, "a@example.com")
    ws, kb, docs, _ = await setup(client, headers)
    dataset = (await make_dataset(client, headers, ws, kb, [
        {"question": QUESTION, "relevant_documents": [docs["guide.txt"]]}])).json()
    run = (await client.post(f"/datasets/{dataset['id']}/runs", headers=headers, json={})).json()
    traces = (await client.get(f"/workspaces/{ws}/traces", headers=headers, params={"kind": "evaluation"})).json()
    assert [t["id"] for t in traces] == [run["metrics"]["trace_id"]]
    t = traces[0]
    assert t["status"] == "ok" and t["knowledge_base_id"] == kb["id"]
    assert t["classification"] == {"intent": "evaluation", "complexity": "batch", "route": "dataset"}
    assert t["models"]["embedding"] == "hashed-128" and t["models"]["rerank"] == "heuristic-rerank"
    assert t["config"]["top_k"] == run["config"]["top_k"] and [n["id"] for n in t["nodes"]] == ["labels", "retrieve", "judge"]
    assert KEY not in json.dumps(t) and KEY not in json.dumps(run)


async def test_judge_skipped_when_not_configured(client, storage_dir, monkeypatch):
    sent = use_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, kb, docs, _ = await setup(client, headers)
    dataset = (await make_dataset(client, headers, ws, kb, [
        {"question": QUESTION, "expected_answer": "Passages are found first.", "relevant_documents": [docs["guide.txt"]]}])).json()
    run = (await client.post(f"/datasets/{dataset['id']}/runs", headers=headers, json={"llm_eval": True})).json()
    assert run["status"] == "complete" and run["llm_eval"] is False and run["llm_score"] is None
    assert run["metrics"]["judge"]["requested"] is True and run["metrics"]["judge"]["ran"] is False
    assert run["metrics"]["judge"]["reason"] == "not_configured" and "llm" not in run["per_question"][0]
    assert sent == []  # no request left the process


async def test_judge_runs_records_failures_and_caps_at_20(client, storage_dir, monkeypatch):
    sent = use_llm(monkeypatch, KEY)
    _, headers = await sign_up(client, "a@example.com")
    ws, kb, docs, _ = await setup(client, headers)
    questions = [{"question": f"{QUESTION} variant {i}", "expected_answer": "Passages are found first.",
                  "relevant_documents": [docs["guide.txt"]]} for i in range(25)]
    dataset = (await make_dataset(client, headers, ws, kb, questions)).json()
    run = (await client.post(f"/datasets/{dataset['id']}/runs", headers=headers, json={"llm_eval": True})).json()
    judged = [q for q in run["per_question"] if "llm" in q]
    assert len(sent) == 20 and len(judged) == 20 and run["metrics"]["questions"] == 25
    assert run["llm_eval"] is True and float(run["llm_score"]) == 4.0 and run["metrics"]["judge"]["judged"] == 20
    assert "EXPECTED ANSWER" in sent[0] and KEY not in json.dumps(run)

    # an unparseable reply and a provider error are recorded per question; the run still completes
    for reply, status, wanted in (("not json at all", 200, "bad_output"), ("{}", 500, "provider_error")):
        use_llm(monkeypatch, KEY, reply=reply, status=status)
        run = (await client.post(f"/datasets/{dataset['id']}/runs", headers=headers, json={"llm_eval": True})).json()
        errors = [q["llm"]["error"] for q in run["per_question"] if "llm" in q]
        assert run["status"] == "complete" and run["llm_score"] is None and errors[0] == wanted
        assert run["metrics"]["judge"]["failed"] == 3 and errors.count("judge_stopped_after_repeated_failures") == len(errors) - 3
    assert run["metrics"]["precision_at_k"] is not None  # retrieval metrics are untouched by judge failures


async def test_embedding_model_mismatch_and_top_k_clamp(client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, kb, docs, _ = await setup(client, headers)
    dataset = (await make_dataset(client, headers, ws, kb, [{"question": QUESTION, "relevant_documents": [docs["guide.txt"]]}])).json()
    url = f"/datasets/{dataset['id']}/runs"
    assert (await client.post(url, headers=headers, json={"config": {"embedding_model": "semantic-bge"}})).status_code == 422
    run = (await client.post(url, headers=headers, json={"config": {"top_k": 40, "retrieval_method": "bm25"}})).json()
    assert run["config"]["top_k"] == 20 and run["metrics"]["k"] == 20
    assert any("reduced to 20" in w for w in run["metrics"]["warnings"])
