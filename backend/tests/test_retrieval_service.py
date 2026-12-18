"""retrieve() over the fixture corpus in Postgres, compared with the legacy retrieval goldens.

Dense is the HEURISTIC hashed embedding ('hashed-128', 128 dims). The golden dense was computed by the legacy code
with the 'semantic-minilm' heuristic (256 dims), a different vector space, so dense/hybrid/rrf overlap measures
how close the two heuristics rank, not an exact port. BM25 is the same algorithm in both.
Run with `-s` to see the parity lines.
"""

import json
import uuid
from pathlib import Path

import pytest

from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.services.rag.bm25 import term_stats
from app.services.rag.embeddings_hashed import embed_text
from app.services.rag.filters import make_filters
from app.services.rag.retrieval import CANDIDATE_DEPTH, MODES, retrieve
from app.services.rag.text import tokenize
from tests.conftest import make_tenant

GOLDEN = Path(__file__).resolve().parents[2] / "fixtures" / "golden"
RET = json.loads((GOLDEN / "retrieval_golden.json").read_text(encoding="utf-8"))
CHUNKING = json.loads((GOLDEN / "chunking.json").read_text(encoding="utf-8"))
CFG = RET["chunking_config_used_for_chunks"]
TEXTS = {(e["document"], c["chunk_index"]): c["text"] for e in CHUNKING["documents"] if e["config"] == CFG for c in e["chunks"]}
DOC_NAMES = list(dict.fromkeys(c["document"] for c in RET["corpus"]))
QUESTIONS = RET["questions"]
TOP_K = RET["params"]["top_n"]
MODEL = "hashed-128"
LEGACY = "legacy-256"  # test-only registry entry: the legacy 256-dim heuristic the golden was made with
GATE = 90.0


async def corpus(session, scope, model=MODEL, embed=True):
    kb = await KnowledgeBaseRepository(session, scope).add(name="kb", embedding_model=model)
    docs = {n: await DocumentRepository(session, scope).add(knowledge_base_id=kb.id, name=n, file_type="txt") for n in DOC_NAMES}
    repo = ChunkRepository(session, scope)
    rows = []
    for c in RET["corpus"]:
        body = TEXTS[(c["document"], c["chunk_index"])]
        freqs, count = term_stats(tokenize(body))
        rows.append({"knowledge_base_id": kb.id, "document_id": docs[c["document"]].id, "document_name": c["document"], "text": body,
                     "page": c["chunk_index"] + 1, "section": "Alpha part" if c["chunk_index"] % 2 == 0 else "Beta part",
                     "chunk_index": c["chunk_index"], "term_freqs": freqs, "term_count": count, "embedding_model": model})
    created = await repo.add_many(rows)
    if embed:
        await repo.add_embeddings(model, [(r.id, embed_text(r.text, "semantic-minilm" if model == LEGACY else model)) for r in created])
    return kb, docs, {c["id"]: r.id for c, r in zip(RET["corpus"], created)}


def golden_ids(q, mode, id_of):
    entries = q["methods"][mode]
    if mode == "bm25":  # legacy pads with zero-score chunks; this service returns only chunks with a query term
        entries = [e for e in entries if e["bm25_score"]]
    return [id_of[e["id"]] for e in entries]


async def parity(session, scope, kb, id_of, label):
    lines, means = [], {}
    for mode in MODES:
        overlaps, below = [], []
        for q in QUESTIONS:
            want = golden_ids(q, mode, id_of)
            got = [r.chunk_id for r in await retrieve(session, scope, kb.id, q["question"], mode, TOP_K)]
            pct = 100.0 * len(set(want) & set(got[: len(want)] if mode == "bm25" else got)) / len(want) if want else 100.0
            overlaps.append(pct)
            if pct < GATE:
                below.append(f"{q['id']}={pct:.0f}%")
        means[mode] = sum(overlaps) / len(overlaps)
        lines.append(f"parity[{label}] {mode:6s} top-{TOP_K} overlap {means[mode]:5.1f}%  (questions below {GATE:.0f}%: {', '.join(below) or 'none'})")
    print("\n" + "\n".join(lines))
    return lines, means


# NOT MET (2026-12-14): dense 77.0, hybrid 88.0, rrf 82.5 on 'hashed-128'; bm25 100.0. Cause: the golden's dense side is
# the 256-dim 'semantic-minilm' heuristic, a different vector space (proved by the next test). strict=True so this
# turns red the day the gate is met and the marker must be removed. No weights were tuned.
@pytest.mark.xfail(strict=True, reason="gate not met on hashed-128: golden dense used the 256-dim semantic-minilm heuristic")
async def test_parity_gate_hashed_128(session):
    _, scope = (await make_tenant(session))[1:]
    kb, _, id_of = await corpus(session, scope)
    lines, means = await parity(session, scope, kb, id_of, "hashed-128")
    assert all(m >= GATE for m in means.values()), "\n".join(lines)


async def test_parity_plumbing_with_the_golden_vector_space(session, monkeypatch):
    """Same retrieve() code and registry, but the KB is stored with the golden's own 256-dim heuristic vectors (a
    test-only registry entry whose encoder is the legacy embedder, query cleaning included). If this passes, the SQL,
    filters, normalisation and fusion match legacy and the hashed-128 gap above is the vector space, not the port."""
    from app.services.rag import embeddings

    monkeypatch.setitem(embeddings.REGISTRY, LEGACY, embeddings.ModelSpec(LEGACY, 256, "semantic", query_prefix="<q>"))

    class LegacyEncoder:
        def encode(self, texts):
            return [embed_text(" ".join(tokenize(t[3:])) or t[3:], "semantic-minilm") if t.startswith("<q>") else embed_text(t, "semantic-minilm")
                    for t in texts]

    embeddings.set_encoder_factory(lambda spec: LegacyEncoder())  # the autouse fixture restores the default
    _, scope = (await make_tenant(session))[1:]
    kb, _, id_of = await corpus(session, scope, model=LEGACY)
    lines, means = await parity(session, scope, kb, id_of, "golden-vectors")
    assert all(m >= GATE for m in means.values()), "\n".join(lines)
    assert means["bm25"] == 100.0 and means["dense"] >= 99.0 and means["hybrid"] >= 99.0
    # rrf is the one mode below 100: legacy also ranks chunks with no query term in the BM25 list


async def test_bm25_scores_equal_golden(session):
    _, scope = (await make_tenant(session))[1:]
    kb, _, id_of = await corpus(session, scope)
    for q in QUESTIONS:
        got = await retrieve(session, scope, kb.id, q["question"], "bm25", TOP_K)
        for r, e in zip(got, [e for e in q["methods"]["bm25"] if e["bm25_score"]]):
            assert r.chunk_id == id_of[e["id"]]
            assert r.score == pytest.approx(e["score"], abs=1e-6) and r.bm25_score == pytest.approx(e["bm25_score"], abs=1e-6)


async def test_results_carry_ranks_scores_and_source_metadata(session):
    _, scope = (await make_tenant(session))[1:]
    kb, _, id_of = await corpus(session, scope)
    for mode in MODES:
        got = await retrieve(session, scope, kb.id, QUESTIONS[0]["question"], mode, 5)
        assert 1 <= len(got) <= 5 and [r.rank for r in got] == list(range(1, len(got) + 1))
        assert [r.score for r in got] == sorted((r.score for r in got), reverse=True)
        assert all(r.document_name in DOC_NAMES and r.text and r.page is not None and r.section for r in got)
    hybrid = await retrieve(session, scope, kb.id, QUESTIONS[0]["question"], "hybrid", 3)
    assert hybrid[0].dense_score is not None  # both raw scores are reported where they exist


async def test_filters_apply_in_every_mode(session):
    _, scope = (await make_tenant(session))[1:]
    kb, docs, _ = await corpus(session, scope)
    only = docs[DOC_NAMES[1]]
    for mode in MODES:
        got = await retrieve(session, scope, kb.id, QUESTIONS[0]["question"], mode, 10, make_filters(document_ids=[only.id]))
        assert {r.document_id for r in got} <= {only.id}
        assert got or mode == "bm25"  # bm25 may have no matching term inside one document


async def test_bad_arguments_and_other_workspace(session):
    _, scope = (await make_tenant(session))[1:]
    kb, _, _ = await corpus(session, scope)
    with pytest.raises(ValueError, match="Unknown retrieval mode"):
        await retrieve(session, scope, kb.id, "x", "fuzzy", 5)
    with pytest.raises(ValueError, match="top_k"):
        await retrieve(session, scope, kb.id, "x", "bm25", 0)
    _, other = (await make_tenant(session))[1:]
    with pytest.raises(Exception):  # a KB of another workspace is not found
        await retrieve(session, other, kb.id, "x", "bm25", 5)
    assert CANDIDATE_DEPTH >= TOP_K and uuid.UUID(int=0)
