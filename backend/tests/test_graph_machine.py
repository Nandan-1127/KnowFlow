"""Node-sequence parity of the Python state machine with fixtures/golden/graph_golden.json. No database.
Run with -s to see one line per query."""

import asyncio

from app.services.graph.machine import orchestrate
from tests.graph_scripted import CASES, GOLDEN, ScriptedRetriever, generate_answer


async def _run(case: dict, retriever=None):
    retriever = retriever or ScriptedRetriever(case)
    out = await orchestrate(case["query"], retriever=retriever, history=case["history"], config=case["config"],
                            generate_answer=generate_answer if case["generate"] else None)
    return out, retriever


def _observed(out, retriever) -> dict:
    nodes = out.state.nodes
    return {  # the fields the gate asks for first, then stricter extras
        "node_sequence": [n["id"] for n in nodes],
        "transitions": [f"{n['id']} -> {n['transition'] or 'null'}" for n in nodes],
        "retry_count": out.state.retries,
        "attempts": retriever.attempts,
        "outcome": out.outcome,
        "final_query": out.state.query,
        "subqueries": out.state.subqueries,
        "assessment": out.state.assessment,
        "evidence_keys": [c.chunk_id for c in out.evidence],
    }


def _first_difference(gold: dict, got: dict) -> str | None:
    for key, value in got.items():
        if value != gold[key]:
            return f"{key}: golden={gold[key]!r} python={value!r}"
    return None


async def test_parity_with_golden():
    assert len(GOLDEN) == 20
    failures = []
    print()
    for gold in GOLDEN:
        try:
            difference = _first_difference(gold, _observed(*await _run(CASES[gold["id"]])))
        except Exception as error:  # noqa: BLE001 - report every query, not only the first crash
            difference = f"{type(error).__name__}: {error}"
        print(f"{gold['id']:22} {difference or 'PASS'}")
        if difference:
            failures.append(gold["id"])
    print(f"{len(GOLDEN) - len(failures)} of {len(GOLDEN)} identical")
    assert not failures


async def test_every_trace_node_has_integer_ms():
    for case in CASES.values():
        out, _ = await _run(case)
        assert out.state.nodes
        for node in out.state.nodes:
            assert set(node) == {"id", "label", "status", "duration_ms", "detail", "transition"}
            assert type(node["duration_ms"]) is int and node["duration_ms"] >= 0, node


async def test_ms_measures_elapsed_time():
    case = CASES["ok-refund"]
    scripted = ScriptedRetriever(case)

    async def slow(query, config):
        await asyncio.sleep(0.05)
        return await scripted(query, config)

    out, _ = await _run(case, retriever=slow)
    assert next(n for n in out.state.nodes if n["id"] == "retrieve")["duration_ms"] >= 40
