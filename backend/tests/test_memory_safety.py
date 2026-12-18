"""nothing may load the whole knowledge base.

A KB with several hundred chunks (two documents, 300 chunks each) goes through retrieval, an assistant message, a
4-variant experiment (one variant on a shadow KB) and an evaluation run. A SQLAlchemy listener records, for every SELECT,
how many rows the driver returned. Limits asserted (the candidate limits in services/rag/retrieval.py):

* a statement that reads chunk TEXT returns at most RERANK_DEPTH (30) rows: only the ranked candidates are loaded;
* any statement on chunks or chunk_embeddings returns at most CANDIDATE_DEPTH (200) rows;
* no statement on chunks returns every chunk of the KB (rows < the KB's chunk count), for a SELECTIVE query.
KNOWN LIMIT (O-2, second test): BM25 fetches term statistics (id, length, term counts: no text, no vector) for EVERY chunk
that contains a query term, so a query made of words present in all chunks returns one small row per chunk of the KB.
The listener sees the rows the asyncpg cursor buffered, so the tests first prove they can see rows at all."""

import asyncio
import uuid

from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.repositories.scope import open_scope
from app.services.rag.retrieval import CANDIDATE_DEPTH, RERANK_DEPTH, retrieve
from tests.test_evaluation_api import KEY, label, use_llm
from tests.test_experiments_api import settled
from tests.test_ingestion_api import wait_done
from tests.test_knowledge_api import new_kb, workspace_id
from tests.test_workspaces_api import sign_up

QUESTION = "topic7"  # selective: only about 1 chunk in 12 contains it
COMMON = "widget gadget"  # present in every chunk: the worst case for BM25 term statistics


def long_text(tag: str) -> str:
    return " ".join(f"Section {i} of {tag} covers topic{i % 37} widget gadget number {i}." for i in range(1, 900))


class Rows:
    """Records (sql, rows returned) for every SELECT on any engine while it is installed."""

    def __init__(self):
        self.seen: list[tuple[str, int]] = []

    def __enter__(self):
        def after(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                self.seen.append((statement, len(getattr(cursor, "_rows", ()) or ())))

        self._after = after
        event.listen(Engine, "after_cursor_execute", after)
        return self

    def __exit__(self, *exc):
        event.remove(Engine, "after_cursor_execute", self._after)

    def on(self, table: str) -> list[tuple[str, int]]:
        return [(sql, n) for sql, n in self.seen if f"FROM {table}" in sql or f"JOIN {table}" in sql]


async def exercise(client, monkeypatch, question):
    """Builds the KB, runs retrieval, a message, a 4-variant experiment and an evaluation run. Returns (rows, total)."""
    use_llm(monkeypatch, KEY)
    user_id, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers, embedding_model="hashed-128", chunking_strategy="fixed", chunk_size=200,
                       chunk_overlap=0)).json()
    for tag in ("alpha", "beta"):
        pasted = await client.post(f"/knowledge-bases/{kb['id']}/documents", headers=headers,
                                   json={"file_type": "paste", "name": f"{tag}.txt", "text": long_text(tag)})
        assert pasted.status_code in (200, 201, 202), pasted.text
        assert (await wait_done(client, headers, kb["id"], pasted.json()["id"]))["status"] == "ready"
    ws = await workspace_id(client, headers)
    total = (await client.get(f"/knowledge-bases/{kb['id']}/chunks", headers=headers, params={"limit": 1})).json()["total"]
    assert total >= 500, total  # several hundred chunks, well above every limit below
    first = (await client.get(f"/knowledge-bases/{kb['id']}/chunks", headers=headers, params={"limit": 1})).json()["items"][0]

    dataset = (await client.post("/datasets", headers=headers, json={
        "workspace_id": ws, "knowledge_base_id": kb["id"], "name": "Fixture",
        "questions": [{"question": question, "relevant_chunks": [label(first)]}]})).json()
    conversation = (await client.post("/conversations", headers=headers,
                                      json={"workspace_id": ws, "knowledge_base_id": kb["id"]})).json()
    variants = [{"retrieval_method": "hybrid", "rerank": True}, {"retrieval_method": "dense", "rerank": False},
                {"retrieval_method": "bm25", "rerank": True},
                {"retrieval_method": "hybrid", "chunking_strategy": "fixed", "chunk_size": 400, "chunk_overlap": 0}]

    with Rows() as rows:
        async with client.sessions() as db:  # plain retrieval, with and without the reranker
            scope = await open_scope(db, user_id, uuid.UUID(ws))
            for rerank in ("none", "heuristic-rerank"):
                found = await retrieve(db, scope, uuid.UUID(kb["id"]), question, "hybrid", 5, None, rerank)
                assert 0 < len(found) <= 5
        message = await client.post(f"/conversations/{conversation['id']}/messages", headers=headers,
                                    json={"question": question})
        assert message.status_code == 201, message.text
        created = await client.post("/experiments", headers=headers, json={
            "workspace_id": ws, "knowledge_base_id": kb["id"], "query": question, "variants": variants})
        assert created.status_code == 201, created.text
        experiment = (await settled(client, headers, created.json()["id"]))["experiment"]
        assert [r["status"] for r in experiment["results"]] == ["done"] * 4 and experiment["results"][3]["is_shadow"]
        run = await client.post(f"/datasets/{dataset['id']}/runs", headers=headers, json={"name": "mem"})
        assert run.status_code == 201, run.text
        await asyncio.sleep(0)

    return rows, total


async def test_nothing_loads_the_whole_knowledge_base(client, monkeypatch):
    rows, total = await exercise(client, monkeypatch, QUESTION)
    # the listener must really see rows, or the limits below prove nothing
    assert len(rows.seen) > 20 and max(n for _, n in rows.seen) >= 1
    chunk_reads = rows.on("chunks")
    assert chunk_reads and any(n >= 1 for _, n in chunk_reads)
    assert any("chunks.text" in sql for sql, _ in chunk_reads)  # chunk text IS read (the ranked candidates)
    for sql, n in chunk_reads:
        if "chunks.text" in sql:  # TEXT limit: ranked candidates only
            assert n <= RERANK_DEPTH, f"{n} chunk-text rows in one statement (limit {RERANK_DEPTH}): {sql[:200]}"
        assert n <= CANDIDATE_DEPTH, f"{n} chunk rows in one statement (limit {CANDIDATE_DEPTH}): {sql[:200]}"
        assert n < total, f"a statement returned every chunk of the KB ({n} of {total}): {sql[:200]}"
    for sql, n in rows.on("chunk_embeddings"):
        assert n <= CANDIDATE_DEPTH and n < total, f"{n} embedding rows in one statement: {sql[:200]}"


async def test_known_limit_bm25_statistics_grow_with_matching_chunks(client, monkeypatch):
    """O-2: documents today's behaviour for a query whose words are in every chunk. It is NOT a pass for the limit above."""
    rows, total = await exercise(client, monkeypatch, COMMON)
    stats = [(sql, n) for sql, n in rows.on("chunks") if "chunks.term_freqs" in sql and "chunks.text" not in sql]
    assert stats and max(n for _, n in stats) == total  # one small row per matching chunk: here every chunk
    assert not any("chunks.text" in sql or "embedding" in sql for sql, _ in stats)  # but never text, never a vector
    for sql, n in rows.on("chunks") + rows.on("chunk_embeddings"):
        if "chunks.text" in sql:
            assert n <= RERANK_DEPTH  # text stays bounded even in the worst case
        elif "term_freqs" not in sql:
            assert n <= CANDIDATE_DEPTH
