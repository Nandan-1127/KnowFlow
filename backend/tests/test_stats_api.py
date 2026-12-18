"""GET /workspaces/{id}/stats. Shadow KBs never count; user B gets 404."""

from tests.test_experiments_api import FOUR, post, settled, setup
from tests.test_knowledge_api import two_users, workspace_id
from tests.test_workspaces_api import sign_up


async def test_empty_workspace_is_all_zeros(client):
    _, headers = await sign_up(client, "a@example.com")
    ws = await workspace_id(client, headers)
    stats = (await client.get(f"/workspaces/{ws}/stats", headers=headers)).json()
    assert set(stats["counts"]) == {"knowledge_bases", "documents", "chunks", "conversations", "experiments",
                                    "datasets", "runs", "traces"}
    assert set(stats["counts"].values()) == {0} and stats["avg_latency"] == 0
    assert stats["recent_traces"] == stats["recent_experiments"] == stats["recent_knowledge_bases"] == []


async def test_counts_leave_out_shadow_knowledge_bases_and_are_scoped(make_client):
    (a, _, a_headers), (b, _, b_headers) = await two_users(make_client)
    ws, kb = await setup(a, a_headers)
    before = (await a.get(f"/workspaces/{ws}/stats", headers=a_headers)).json()["counts"]
    exp = (await settled(a, a_headers, (await post(a, a_headers, ws, kb, FOUR)).json()["id"]))["experiment"]
    assert exp["results"][3]["is_shadow"]  # a shadow KB with its own documents and chunks now exists
    stats = (await a.get(f"/workspaces/{ws}/stats", headers=a_headers)).json()
    assert before["knowledge_bases"] == 1 and before["documents"] == 1 and before["chunks"] > 0
    assert stats["counts"] == {**before, "experiments": 1, "traces": 1}  # nothing from the shadow was counted
    assert [k["id"] for k in stats["recent_knowledge_bases"]] == [kb["id"]]
    recent = stats["recent_experiments"][0]
    assert recent["id"] == exp["id"] and recent["variant_count"] == 4 and recent["status"] == "completed"
    assert recent["best_variant"] == exp["best_variant"] and "results" not in recent
    assert [t["id"] for t in stats["recent_traces"]] == [exp["trace_id"]] and stats["avg_latency"] >= 0
    traces = (await a.get(f"/workspaces/{ws}/traces/stats", headers=a_headers)).json()
    assert (traces["total"], traces["errors"], traces["warnings"]) == (1, 0, 0) and traces["avg_total_ms"] >= 0
    assert (await b.get(f"/workspaces/{ws}/stats", headers=b_headers)).status_code == 404
