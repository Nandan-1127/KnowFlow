"""The compiled LangGraph StateGraph against the golden AND the plain machine (same 20 queries). No database."""

import asyncio

from app.services.graph.build import compile_graph, run_graph
from app.services.graph.machine import orchestrate
from tests.graph_scripted import CASES, GOLDEN, ScriptedRetriever, generate_answer
from tests.test_graph_machine import _first_difference, _observed


async def _graph(case: dict, graph, retriever=None, thread_id: str | None = None):
    retriever = retriever or ScriptedRetriever(case)
    out = await run_graph(graph, case["query"], retriever=retriever, conversation_id=thread_id or case["id"],
                          history=case["history"], config=case["config"],
                          generate_answer=generate_answer if case["generate"] else None)
    return out, retriever


async def _machine(case: dict):
    retriever = ScriptedRetriever(case)
    out = await orchestrate(case["query"], retriever=retriever, history=case["history"], config=case["config"],
                            generate_answer=generate_answer if case["generate"] else None)
    return out, retriever


async def test_graph_parity_with_golden_and_machine():
    assert len(GOLDEN) == 20
    graph, failures = compile_graph(), []
    print()
    for gold in GOLDEN:
        case = CASES[gold["id"]]
        try:
            got = _observed(*await _graph(case, graph))
            difference = _first_difference(gold, got)
            if not difference:  # also identical to the machine, field for field
                difference = _first_difference(_observed(*await _machine(case)), got)
        except Exception as error:  # noqa: BLE001 - report every query, not only the first crash
            difference = f"{type(error).__name__}: {error}"
        print(f"{gold['id']:22} {difference or 'PASS'}")
        if difference:
            failures.append(gold["id"])
    print(f"{len(GOLDEN) - len(failures)} of {len(GOLDEN)} identical")
    assert not failures


async def test_graph_trace_has_per_node_ms():
    graph = compile_graph()
    for case in CASES.values():
        out, _ = await _graph(case, graph)
        assert out.state.nodes
        for node in out.state.nodes:
            assert set(node) == {"id", "label", "status", "duration_ms", "detail", "transition"}
            assert type(node["duration_ms"]) is int and node["duration_ms"] >= 0, node
        assert out.timings["total"] >= 0


async def test_graph_ms_measures_elapsed_time():
    case = CASES["ok-refund"]
    scripted = ScriptedRetriever(case)

    async def slow(query, config):
        await asyncio.sleep(0.05)
        return await scripted(query, config)

    out, _ = await _graph(case, compile_graph(), retriever=slow)
    assert next(n for n in out.state.nodes if n["id"] == "retrieve")["duration_ms"] >= 40
    assert out.timings["retrieval"] >= 40


async def test_two_thread_ids_do_not_share_state():
    graph = compile_graph()
    a, b = CASES["ok-refund"], next(c for c in CASES.values() if c["query"] != CASES["ok-refund"]["query"])
    out_a, _ = await _graph(a, graph, thread_id="conv-A")
    out_b, _ = await _graph(b, graph, thread_id="conv-B")
    snap_a = (await graph.aget_state({"configurable": {"thread_id": "conv-A"}})).values
    snap_b = (await graph.aget_state({"configurable": {"thread_id": "conv-B"}})).values
    assert snap_a["original_query"] == a["query"] and snap_b["original_query"] == b["query"]
    assert [n["id"] for n in snap_a["nodes"]] == [n["id"] for n in out_a.state.nodes]
    assert [n["id"] for n in snap_b["nodes"]] == [n["id"] for n in out_b.state.nodes]
    assert snap_a["nodes"] is not snap_b["nodes"]
    empty = await graph.aget_state({"configurable": {"thread_id": "conv-C"}})
    assert not empty.values  # a third, unused thread sees nothing
