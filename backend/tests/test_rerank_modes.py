"""rerank is an enum (none | heuristic-rerank | cross-encoder) end to end.

Every cross-encoder score here comes from FakePairScorer: it is FAKE (hash-derived, not a relevance judgement) and
no ML package is imported. The one test marked `models` runs the real model (RUN_MODEL_TESTS=1, `ml` extra)."""

import json
import os
import sys

import pytest
from pydantic import ValidationError

from app.schemas.assistant import ConversationCreate, MessageCreate
from app.schemas.evaluation import RunCreate
from app.schemas.experiment import VariantIn
from app.schemas.rag import RagConfig, merge_config, rerank_mode
from app.services.rag import rerank_cross
from app.services.rag.embeddings import MissingMLPackage
from tests.fakes import FakePairScorer
from tests.test_assistant_api import ask, setup_chat, use_llm
from tests.test_evaluation_api import QUESTION, make_dataset
from tests.test_evaluation_api import setup as eval_setup
from tests.test_evaluation_api import use_llm as eval_llm
from tests.test_experiments_api import post, settled
from tests.test_experiments_api import setup as exp_setup
from tests.test_workspaces_api import sign_up

MODES = ("none", "heuristic-rerank", "cross-encoder")
HINT = "no silent fallback to the heuristic"


@pytest.fixture(autouse=True)
def fake_scorer():
    scorer = FakePairScorer()
    rerank_cross.set_scorer_factory(lambda: scorer)
    yield scorer
    rerank_cross.set_scorer_factory(None)


def no_package(monkeypatch):
    def boom():
        raise MissingMLPackage(rerank_cross.CROSS_INSTALL_HELP)

    rerank_cross.set_scorer_factory(boom)


# ---- schema: enum, default, old booleans, validation everywhere a config is accepted --------------------------------

def test_default_and_enum_values():
    assert RagConfig().rerank == "heuristic-rerank"
    assert [RagConfig(rerank=m).rerank for m in MODES] == list(MODES)


def test_old_booleans_still_load():
    assert RagConfig(rerank=True).rerank == "heuristic-rerank" and RagConfig(rerank=False).rerank == "none"
    assert merge_config({"rerank": False})["rerank"] == "none"  # a stored conversation config
    assert merge_config({"rerank": True})["rerank"] == "heuristic-rerank"
    assert merge_config({"rerank": "none"}, RagConfig(rerank=True, top_k=3))["rerank"] == "heuristic-rerank"
    assert merge_config({"rerank": "cross-encoder"})["rerank"] == "cross-encoder"
    assert merge_config(None)["rerank"] == "heuristic-rerank"
    assert [rerank_mode({"rerank": v}) for v in (True, False, "cross-encoder")] == ["heuristic-rerank", "none", "cross-encoder"]
    assert rerank_mode({}) == "heuristic-rerank"  # key missing in a very old row


@pytest.mark.parametrize("bad", ["bogus", "cross_encoder", "", 1, None])
def test_invalid_values_are_rejected_in_every_request_schema(bad):
    for build in (lambda: RagConfig(rerank=bad), lambda: VariantIn(rerank=bad),
                  lambda: ConversationCreate(workspace_id="00000000-0000-0000-0000-000000000001",
                                             knowledge_base_id="00000000-0000-0000-0000-000000000002",
                                             config={"rerank": bad}),
                  lambda: MessageCreate(question="q", config={"rerank": bad}),
                  lambda: RunCreate(config={"rerank": bad})):
        with pytest.raises(ValidationError):
            build()
    with pytest.raises(ValueError):
        rerank_mode({"rerank": bad})


# ---- conversation message ---------------------------------------------------------------------------------------

LABELS = {"none": None, "heuristic-rerank": "heuristic-rerank", "cross-encoder": "cross-encoder"}
NODE = {"none": "Heuristic rerank", "heuristic-rerank": "Heuristic rerank", "cross-encoder": "Cross-encoder rerank"}


@pytest.mark.parametrize("mode", MODES)
async def test_message_uses_the_chosen_reranker(client, storage_dir, monkeypatch, fake_scorer, mode):
    use_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, conversation = await setup_chat(client, headers, rerank=mode, top_k=4, rerank_top_k=3)
    assert conversation["config"]["rerank"] == mode
    response = await ask(client, headers, conversation, "How does retrieval augmented generation answer?")
    assert response.status_code == 201, response.text
    answer = response.json()["assistant_message"]
    evidence = answer["evidence"]
    assert evidence
    assert all(e["reranker"] == LABELS[mode] for e in evidence)
    if mode == "none":
        assert all(e["rerank_score"] is None and e["rerank_rank"] is None for e in evidence)
        assert fake_scorer.calls == []
    else:
        assert all(e["rerank_score"] is not None and e["rerank_rank"] and e["original_rank"] for e in evidence)
        assert len(evidence) <= 3
    assert bool(fake_scorer.calls) is (mode == "cross-encoder")
    assert all(len(call) <= 16 for call in fake_scorer.calls) and sum(map(len, fake_scorer.calls)) <= 30  # 30 cap

    trace = (await client.get(f"/workspaces/{ws}/traces", headers=headers, params={"kind": "assistant"})).json()[0]
    assert trace["models"]["rerank"] == mode
    node = next(n for n in trace["nodes"] if n["id"] == "rerank")
    assert NODE[mode] in json.dumps(node)  # the node names the reranker that ran ("Heuristic" vs "Cross-encoder")
    assert (node["status"] == "skipped") is (mode == "none")
    assert isinstance(trace["rerank_ms"], int) and trace["rerank_ms"] >= 0


async def test_message_with_an_old_boolean_config_still_works(client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, conversation = await setup_chat(client, headers)
    response = await ask(client, headers, conversation, "How does retrieval augmented generation answer?",
                         config={"rerank": False})
    assert response.status_code == 201, response.text
    assert all(e["reranker"] is None for e in response.json()["assistant_message"]["evidence"])


async def test_cross_encoder_without_the_package_fails_clearly_and_traces_the_reason(
        client, storage_dir, monkeypatch):
    use_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, conversation = await setup_chat(client, headers, rerank="cross-encoder")
    no_package(monkeypatch)
    response = await ask(client, headers, conversation, "How does retrieval augmented generation answer?")
    assert response.status_code == 503 and HINT in response.json()["detail"]
    assert "pip install" in response.json()["detail"]  # the install hint, not a bare 502
    trace = (await client.get(f"/workspaces/{ws}/traces", headers=headers, params={"kind": "assistant"})).json()[0]
    assert trace["status"] == "error" and HINT in trace["error"]
    detail = (await client.get(f"/conversations/{conversation['id']}", headers=headers)).json()
    assert [m["role"] for m in detail["messages"]] == ["user"]  # the question survives; no answer is invented


# ---- experiment: two variants ------------------------------------------------------------------------------------

@pytest.mark.parametrize("pair", [("none", "cross-encoder"), ("heuristic-rerank", "cross-encoder"),
                                  ("none", "heuristic-rerank")])
async def test_two_variant_experiment_passes_each_reranker(client, fake_scorer, pair):
    _, headers = await sign_up(client, "a@example.com")
    ws, kb = await exp_setup(client, headers)
    created = await post(client, headers, ws, kb, [{"retrieval_method": "bm25", "rerank": m} for m in pair])
    assert created.status_code == 201, created.text
    exp = (await settled(client, headers, created.json()["id"]))["experiment"]
    assert exp["status"] == "completed"
    for mode, result in zip(pair, exp["results"]):
        assert result["status"] == "done" and result["error"] is None, result
        assert result["config"]["rerank"] == mode
        first = result["ranking"][0]
        assert first["reranker"] == LABELS[mode] and first["reranked"] is (mode != "none")
        if mode == "none":
            assert first["rerank_score"] is None and result["rerank_ms"] == 0
        else:
            assert first["rerank_score"] is not None and first["original_rank"] and first["new_rank"] == 1
    assert exp["results"][0]["label"] != exp["results"][1]["label"]  # the label tells the variants apart
    assert bool(fake_scorer.calls) is ("cross-encoder" in pair)


async def test_experiment_accepts_old_booleans_and_rejects_bad_values(client):
    _, headers = await sign_up(client, "a@example.com")
    ws, kb = await exp_setup(client, headers)
    ok = await post(client, headers, ws, kb, [{"rerank": True}, {"rerank": False}])
    assert ok.status_code == 201, ok.text
    exp = (await settled(client, headers, ok.json()["id"]))["experiment"]
    assert [r["config"]["rerank"] for r in exp["results"]] == ["heuristic-rerank", "none"]
    bad = await post(client, headers, ws, kb, [{"rerank": "bogus"}, {"rerank": "none"}])
    assert bad.status_code == 422


async def test_experiment_variant_without_the_package_fails_alone_with_the_hint(client, monkeypatch):
    _, headers = await sign_up(client, "a@example.com")
    ws, kb = await exp_setup(client, headers)
    no_package(monkeypatch)
    created = await post(client, headers, ws, kb, [{"rerank": "cross-encoder"}, {"rerank": "none"}])
    exp = (await settled(client, headers, created.json()["id"]))["experiment"]
    failed, fine = exp["results"]
    assert failed["status"] == "error" and HINT in failed["error"]
    assert fine["status"] == "done"  # one bad variant does not fail the others


# ---- evaluation run -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("mode", MODES)
async def test_run_passes_the_chosen_reranker(client, storage_dir, monkeypatch, fake_scorer, mode):
    eval_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, kb, docs, _ = await eval_setup(client, headers)
    dataset = (await make_dataset(client, headers, ws, kb,
                                  [{"question": QUESTION, "relevant_documents": [docs["guide.txt"]]}])).json()
    run = await client.post(f"/datasets/{dataset['id']}/runs", headers=headers,
                            json={"config": {"top_k": 5, "retrieval_method": "bm25", "rerank": mode}})
    assert run.status_code == 201, run.text
    body = run.json()
    assert body["status"] == "complete" and body["config"]["rerank"] == mode
    rows = body["per_question"][0]["retrieved"]
    assert rows and all(r["reranker"] == LABELS[mode] for r in rows)
    if mode == "none":
        assert all(r["original_rank"] is None and r["rerank_score"] is None and r["rerank_ms"] is None for r in rows)
    else:
        assert [r["new_rank"] for r in rows] == [r["rank"] for r in rows]
        assert all(r["original_rank"] and r["rerank_score"] is not None and r["rerank_ms"] >= 0 for r in rows)
    assert bool(fake_scorer.calls) is (mode == "cross-encoder")
    trace = (await client.get(f"/workspaces/{ws}/traces", headers=headers, params={"kind": "evaluation"})).json()[0]
    assert trace["models"]["rerank"] == mode


async def test_run_without_the_package_records_the_hint_per_question(client, storage_dir, monkeypatch):
    eval_llm(monkeypatch, "")
    _, headers = await sign_up(client, "a@example.com")
    ws, kb, docs, _ = await eval_setup(client, headers)
    dataset = (await make_dataset(client, headers, ws, kb,
                                  [{"question": QUESTION, "relevant_documents": [docs["guide.txt"]]}])).json()
    no_package(monkeypatch)
    run = await client.post(f"/datasets/{dataset['id']}/runs", headers=headers,
                            json={"config": {"top_k": 5, "retrieval_method": "bm25", "rerank": "cross-encoder"}})
    assert run.status_code == 201, run.text
    row = run.json()["per_question"][0]
    assert row["status"] == "error" and HINT in row["error"]  # no silent fallback to another reranker
    assert "no fallback" in json.dumps(run.json())  # the run-level warning says why


# ---- /capabilities ------------------------------------------------------------------------------------------------

async def test_capabilities_requires_login(client):
    assert (await client.get("/capabilities")).status_code == 401


async def test_capabilities_without_ml_and_without_importing_torch(client, monkeypatch):
    from app.api.v1 import capabilities
    _, headers = await sign_up(client, "a@example.com")
    before = {name for name in ("torch", "sentence_transformers") if name in sys.modules}
    monkeypatch.setattr(capabilities, "ml_installed", lambda: False)
    got = (await client.get("/capabilities", headers=headers)).json()
    assert isinstance(got["llm_configured"], bool)
    assert got["ml_installed"] is False and got["semantic_models_available"] == []
    assert got["rerankers_available"] == ["none", "heuristic-rerank"]
    assert {name for name in ("torch", "sentence_transformers") if name in sys.modules} == before  # nothing imported


async def test_capabilities_with_ml_reports_all_without_loading_a_model(client, monkeypatch, fake_scorer):
    from app.api.v1 import capabilities
    _, headers = await sign_up(client, "a@example.com")
    monkeypatch.setattr(capabilities, "ml_installed", lambda: True)
    got = (await client.get("/capabilities", headers=headers)).json()
    assert got["ml_installed"] is True
    assert got["semantic_models_available"] == ["semantic-minilm", "semantic-bge"]
    assert set(got["rerankers_available"]) == set(MODES)
    assert fake_scorer.calls == [] and not rerank_cross.get_cross_reranker().loaded  # importability only
    assert set(got) == {"ml_installed", "semantic_models_available", "rerankers_available", "llm_configured"}


def test_ml_installed_uses_find_spec_not_import(monkeypatch):
    import importlib.util

    from app.api.v1 import capabilities
    seen = []
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: seen.append(name) or object())
    assert capabilities.ml_installed() is True and seen == ["sentence_transformers", "torch"]
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None if name == "torch" else object())
    assert capabilities.ml_installed() is False


# ---- real model (your machine) ---------------------------------------------------------------------------------

@pytest.mark.models
@pytest.mark.skipif(os.environ.get("RUN_MODEL_TESTS") != "1", reason="set RUN_MODEL_TESTS=1 to load the real model")
def test_real_cross_encoder_ranks_the_paraphrased_refund_passage_first():
    from app.services.rag.rerank_cross import CrossEncoderReranker
    from app.services.rag.rerank_types import RerankCandidate
    from scripts.benchmark_embeddings import load_fixture

    rerank_cross.set_scorer_factory(None)
    chunks, _ = load_fixture()
    candidates = [RerankCandidate(i, t) for i, t in chunks.items()]
    result = CrossEncoderReranker().rerank("how do I get my money back", candidates)
    assert result.reranker == "cross-encoder" and len(result.hits) == len(candidates)
    top = next(h for h in result.hits if h.new_rank == 1)
    assert top.chunk_id == "p08"  # the refund passage that shares no key words with the question
    assert [h.score for h in sorted(result.hits, key=lambda h: h.new_rank)] == sorted((h.score for h in result.hits), reverse=True)
