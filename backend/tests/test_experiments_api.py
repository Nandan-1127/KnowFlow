"""Pipeline Studio experiments. No provider is involved (Studio generates no answer); encoders are the
autouse fakes and every KB here uses hashed-128. A second user must get 404 everywhere."""

import asyncio
import uuid

from app.repositories.scope import open_scope
from app.schemas.experiment import ExperimentCreate
from app.services.storage import get_storage
from app.services.studio import experiments as studio
from app.services.studio.experiments import create_experiment
from tests.test_ingestion_api import TEXT, make_doc, wait_done
from tests.test_knowledge_api import new_kb, two_users, workspace_id
from tests.test_shadow_kb import Jobs
from tests.test_workspaces_api import sign_up

QUERY = "How does retrieval augmented generation find passages first?"
PARENT = dict(chunking_strategy="recursive", chunk_size=300, chunk_overlap=30, embedding_model="hashed-128")
FOUR = [
    {"retrieval_method": "hybrid", "rerank": True},
    {"retrieval_method": "dense", "rerank": False},
    {"retrieval_method": "bm25", "rerank": True},
    {"retrieval_method": "hybrid", "rerank": False, "chunking_strategy": "fixed", "chunk_size": 200, "chunk_overlap": 0},
]


async def setup(client, headers):
    kb = (await new_kb(client, headers, **PARENT)).json()
    _, doc_id = await make_doc(client, headers, kb["id"], "guide.txt", TEXT.encode(), "text/plain")
    assert (await wait_done(client, headers, kb["id"], doc_id))["status"] == "ready"
    return await workspace_id(client, headers), kb


async def post(client, headers, ws, kb, variants, **extra):
    body = {"workspace_id": ws, "knowledge_base_id": kb["id"], "query": QUERY, "variants": variants, **extra}
    return await client.post("/experiments", headers=headers, json=body)


async def settled(client, headers, experiment_id):
    for _ in range(200):
        detail = (await client.get(f"/experiments/{experiment_id}", headers=headers)).json()
        if detail["experiment"]["status"] != "preparing":
            return detail
        await asyncio.sleep(0.05)
    raise AssertionError(f"experiment never left 'preparing': {[r['status'] for r in detail['experiment']['results']]} best={detail['experiment']['best_variant']} total={detail['experiment']['total_ms']}")


async def test_four_variants_store_results_best_variant_and_a_studio_trace(client):
    _, headers = await sign_up(client, "a@example.com")
    ws, kb = await setup(client, headers)
    created = await post(client, headers, ws, kb, FOUR, name="Four ways")
    assert created.status_code == 201, created.text
    detail = await settled(client, headers, created.json()["id"])
    exp = detail["experiment"]
    assert exp["status"] == "completed" and exp["name"] == "Four ways" and detail["kb"]["id"] == kb["id"]
    assert len(exp["results"]) == 4 and len(exp["configs"]) == 4
    for result in exp["results"]:
        assert result["status"] == "done" and result["error"] is None, result
        assert isinstance(result["retrieval_ms"], int) and result["retrieval_ms"] >= 0
        assert isinstance(result["rerank_ms"], int) and result["rerank_ms"] >= 0
        assert result["total_ms"] >= result["retrieval_ms"] and result["candidate_pool"] > 0
        assert 0 < result["result_count"] == len(result["ranking"]) <= 6
        first = result["ranking"][0]
        assert {"chunk_id", "document_name", "score", "rerank_score", "original_rank", "new_rank"} <= set(first)
        assert first["document_name"] == "guide.txt" and "text" not in first
    assert exp["results"][0]["ranking"][0]["reranked"] is True and exp["results"][1]["ranking"][0]["reranked"] is False
    assert exp["results"][0]["rerank_ms"] >= 0 and exp["results"][1]["rerank_ms"] == 0
    # variant 4 changed the chunking: it ran on a hidden shadow KB, the others on the parent
    assert [r["is_shadow"] for r in exp["results"]] == [False, False, False, True]
    assert exp["results"][3]["knowledge_base_id"] != kb["id"] and exp["results"][0]["knowledge_base_id"] == kb["id"]
    assert exp["results"][3]["config"]["chunk_size"] == 200 and exp["configs"][1]["chunk_size"] == 300
    # best_variant: highest mean of the top 3, ties keep the first
    scores = [r["mean_top_score"] for r in exp["results"]]
    best = scores.index(max(scores))
    assert exp["best_variant"] == exp["results"][best]["label"]
    assert [r["is_best"] for r in exp["results"]] == [i == best for i in range(4)]
    assert "Heuristic" in exp["notes"] and exp["total_ms"] >= 0
    # one studio trace with a node per variant, found through the experiment
    trace = (await client.get(f"/traces/{exp['trace_id']}", headers=headers)).json()["trace"]
    assert trace["kind"] == "studio" and trace["status"] == "ok" and trace["query"] == QUERY
    assert len(trace["nodes"]) == 4 and all(n["retrieval_ms"] >= 0 and "rerank_ms" in n for n in trace["nodes"])
    assert all("text" not in node and "snippet" not in node for node in trace["nodes"])
    listing = (await client.get(f"/workspaces/{ws}/experiments", headers=headers)).json()
    assert [e["id"] for e in listing] == [exp["id"]] and listing[0]["trace_id"] is None
    stats = (await client.get(f"/workspaces/{ws}/traces", headers=headers, params={"kind": "studio"})).json()
    assert len(stats) == 1
    assert (await client.delete(f"/experiments/{exp['id']}", headers=headers)).json() == {"ok": True}
    assert (await client.get(f"/experiments/{exp['id']}", headers=headers)).status_code == 404


async def test_one_variant_and_five_variants_are_rejected_and_nothing_is_stored(client):
    _, headers = await sign_up(client, "a@example.com")
    ws, kb = await setup(client, headers)
    one = {"retrieval_method": "dense"}
    assert (await post(client, headers, ws, kb, [one])).status_code == 422
    assert (await post(client, headers, ws, kb, [one] * 5)).status_code == 422
    assert (await post(client, headers, ws, kb, [])).status_code == 422
    assert (await post(client, headers, ws, kb, [one, {"top_k": 0}])).status_code == 422
    assert (await post(client, headers, ws, kb, [one, {"chunk_size": 200, "chunk_overlap": 200}])).status_code == 422
    assert (await post(client, headers, ws, kb, [one, one], query="ab")).status_code == 422
    assert (await client.get(f"/workspaces/{ws}/experiments", headers=headers)).json() == []
    two = await post(client, headers, ws, kb, [one, {"retrieval_method": "bm25"}])
    assert two.status_code == 201 and len(two.json()["results"]) == 2


async def test_one_failing_variant_is_recorded_and_the_others_still_finish(client, monkeypatch):
    _, headers = await sign_up(client, "a@example.com")
    ws, kb = await setup(client, headers)
    real = studio.retrieve

    async def flaky(session, scope, kb_id, query, mode="hybrid", *args, **kwargs):
        if mode == "rrf":
            raise RuntimeError("index exploded")
        return await real(session, scope, kb_id, query, mode, *args, **kwargs)

    monkeypatch.setattr(studio, "retrieve", flaky)
    variants = [{"retrieval_method": "dense"}, {"retrieval_method": "rrf"}, {"retrieval_method": "bm25"}]
    exp = (await settled(client, headers, (await post(client, headers, ws, kb, variants)).json()["id"]))["experiment"]
    assert exp["status"] == "completed"
    assert [r["status"] for r in exp["results"]] == ["done", "error", "done"]
    assert "index exploded" in exp["results"][1]["error"] and exp["results"][1]["ranking"] == []
    assert exp["best_variant"] in (exp["results"][0]["label"], exp["results"][2]["label"])
    assert exp["results"][1]["is_best"] is False
    trace = (await client.get(f"/traces/{exp['trace_id']}", headers=headers)).json()["trace"]
    assert [n["status"] for n in trace["nodes"]] == ["ok", "error", "ok"] and "index exploded" in trace["error"]
    # every variant failing: the experiment is "failed", has no best_variant, and still has its trace
    both = [{"retrieval_method": "rrf"}, {"retrieval_method": "rrf", "top_k": 3}]
    dead = (await settled(client, headers, (await post(client, headers, ws, kb, both)).json()["id"]))["experiment"]
    assert dead["status"] == "failed" and dead["best_variant"] is None and dead["trace_id"]


async def test_a_variant_that_cannot_be_built_fails_alone(client):
    _, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers, **{**PARENT, "chunk_size": 800, "chunk_overlap": 300})).json()
    _, doc_id = await make_doc(client, headers, kb["id"], "guide.txt", TEXT.encode(), "text/plain")
    assert (await wait_done(client, headers, kb["id"], doc_id))["status"] == "ready"
    ws = await workspace_id(client, headers)
    # size 200 with the parent's overlap of 300 is not a valid chunking: that variant fails, the other one runs
    variants = [{"retrieval_method": "dense"}, {"chunk_size": 200, "retrieval_method": "bm25"}]
    exp = (await settled(client, headers, (await post(client, headers, ws, kb, variants)).json()["id"]))["experiment"]
    assert [r["status"] for r in exp["results"]] == ["done", "error"] and "overlap" in exp["results"][1]["error"]
    assert exp["status"] == "completed" and exp["best_variant"] == exp["results"][0]["label"]
    assert exp["results"][1]["knowledge_base_id"] == kb["id"] and exp["results"][1]["is_shadow"] is False


async def test_a_second_user_gets_404_everywhere(make_client):
    (a, _, a_headers), (b, _, b_headers) = await two_users(make_client)
    ws, kb = await setup(a, a_headers)
    exp = (await settled(a, a_headers, (await post(a, a_headers, ws, kb, FOUR[:2])).json()["id"]))["experiment"]
    assert (await post(b, b_headers, ws, kb, FOUR[:2])).status_code == 404  # A's workspace
    b_ws = await workspace_id(b, b_headers)
    assert (await post(b, b_headers, b_ws, kb, FOUR[:2])).status_code == 404  # A's knowledge base, B's workspace
    assert (await b.get(f"/experiments/{exp['id']}", headers=b_headers)).status_code == 404
    assert (await b.delete(f"/experiments/{exp['id']}", headers=b_headers)).status_code == 404
    assert (await b.get(f"/workspaces/{ws}/experiments", headers=b_headers)).status_code == 404
    assert (await b.get(f"/workspaces/{b_ws}/experiments", headers=b_headers)).json() == []
    assert (await a.get(f"/experiments/{exp['id']}", headers=a_headers)).status_code == 200  # untouched
    assert (await a.get(f"/experiments/{uuid.uuid4()}", headers=a_headers)).status_code == 404


async def test_an_experiment_waits_in_preparing_until_the_shadow_build_is_done(client):
    user_id, headers = await sign_up(client, "a@example.com")
    ws, kb = await setup(client, headers)
    jobs = Jobs()  # stands in for BackgroundTasks; the tests share one connection, so tasks are run by hand
    body = ExperimentCreate(workspace_id=ws, knowledge_base_id=kb["id"], query=QUERY, variants=FOUR[:1] + FOUR[3:])
    async with client.sessions() as db:
        scope = await open_scope(db, user_id, uuid.UUID(ws))
        row = await create_experiment(db, scope, user_id, client.sessions, get_storage(), body, jobs)
        experiment_id = row.id
    assert len(jobs.queued) == 2  # the shadow build, then the experiment
    waiting = (await client.get(f"/experiments/{experiment_id}", headers=headers)).json()["experiment"]
    assert waiting["status"] == "preparing" and waiting["trace_id"] is None and waiting["best_variant"] is None
    assert [r["status"] for r in waiting["results"]] == ["preparing", "preparing"] and waiting["notes"]
    for fn, args in jobs.queued:
        await fn(*args)
    done = (await client.get(f"/experiments/{experiment_id}", headers=headers)).json()["experiment"]
    assert done["status"] == "completed" and [r["status"] for r in done["results"]] == ["done", "done"]
    assert done["best_variant"] and done["trace_id"]
