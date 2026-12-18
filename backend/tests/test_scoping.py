"""Workspace A must never read or change workspace B's rows."""

import math
import random

import pytest
from sqlalchemy import delete, func, literal_column, select, text, update

from app.db.base import Base, WorkspaceOwned
from app.models import Chunk, ChunkEmbedding, KnowledgeBase, Workspace
from app.repositories.chunks import ChunkRepository, pad_vector
from app.repositories.conversations import ConversationRepository, MessageRepository
from app.repositories.documents import DocumentRepository
from app.repositories.evaluation import DatasetRepository, RunRepository
from app.repositories.experiments import ExperimentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.scope import NotInWorkspace, UnscopedQueryError, WorkspaceScope, open_scope
from app.repositories.traces import TraceRepository
from app.repositories.workspaces import WorkspaceRepository
from tests.conftest import make_tenant

REPOS = [KnowledgeBaseRepository, DocumentRepository, ChunkRepository, ConversationRepository, MessageRepository,
         ExperimentRepository, DatasetRepository, RunRepository, TraceRepository]


async def seed(session, scope):
    """One row in every workspace-owned table."""
    def repo(cls):
        return cls(session, scope)

    kb = await repo(KnowledgeBaseRepository).add(name="kb")
    doc = await repo(DocumentRepository).add(knowledge_base_id=kb.id, name="d", file_type="txt")
    chunk = await repo(ChunkRepository).add(
        knowledge_base_id=kb.id, document_id=doc.id, document_name="d", text="secret", chunk_index=0)
    conversation = await repo(ConversationRepository).add(knowledge_base_id=kb.id)
    message = await repo(MessageRepository).add(conversation_id=conversation.id, role="user", content="q")
    experiment = await repo(ExperimentRepository).add(knowledge_base_id=kb.id, query="q")
    dataset = await repo(DatasetRepository).add(knowledge_base_id=kb.id, name="ds")
    run = await repo(RunRepository).add(dataset_id=dataset.id, knowledge_base_id=kb.id, config={}, metrics={})
    trace = await repo(TraceRepository).add(kind="assistant")
    await repo(ChunkRepository).add_embedding(chunk.id, "hashed-128", [1.0] * 128)
    rows = [kb, doc, chunk, conversation, message, experiment, dataset, run, trace]
    return dict(zip(REPOS, rows))


@pytest.fixture
async def two(session):
    a = await make_tenant(session)
    b = await make_tenant(session)
    return a, b, await seed(session, b[2])


def test_every_owned_table_has_a_repository():
    owned = {m.class_ for m in Base.registry.mappers if issubclass(m.class_, WorkspaceOwned)}
    assert owned == {r.model for r in REPOS}


@pytest.mark.parametrize("repo_cls", REPOS)
async def test_cannot_read_update_or_delete_other_workspace(session, two, repo_cls):
    (_, _, scope_a), (_, _, scope_b), rows = two
    row = rows[repo_cls]
    a, b = repo_cls(session, scope_a), repo_cls(session, scope_b)

    assert (await b.get(row.id)) is not None  # the row really exists
    assert await a.get(row.id) is None
    assert await a.list() == []
    assert await a.count() == 0
    assert await a.list(repo_cls.model.workspace_id == scope_b.workspace_id) == []  # filters cannot widen
    with pytest.raises(NotInWorkspace):
        await a.update(row.id)
    with pytest.raises(NotInWorkspace):
        await a.delete(row.id)
    assert await b.count() == 1


async def test_cannot_reference_other_workspace_rows(session, two):
    (_, _, scope_a), _, rows = two
    kb_b, chunk_b = rows[KnowledgeBaseRepository], rows[ChunkRepository]
    with pytest.raises(NotInWorkspace):
        await DocumentRepository(session, scope_a).add(knowledge_base_id=kb_b.id, name="x", file_type="txt")
    with pytest.raises(NotInWorkspace):
        await TraceRepository(session, scope_a).add(kind="assistant", knowledge_base_id=kb_b.id)
    chunks = ChunkRepository(session, scope_a)
    with pytest.raises(NotInWorkspace):
        await chunks.add_embedding(chunk_b.id, "x", [1.0])
    with pytest.raises(NotInWorkspace):
        await chunks.get_embedding(chunk_b.id, "hashed-128")


async def test_filters_cannot_smuggle_sql_or_other_tables(session, two):
    (_, _, scope_a), _, _ = two
    repo = KnowledgeBaseRepository(session, scope_a)
    for clause in (text("1=1 OR true"), literal_column("true OR true"), select(Chunk.id).exists(),
                   Chunk.text == "secret"):
        with pytest.raises(ValueError):
            await repo.list(clause)
        with pytest.raises(ValueError):
            await repo.count(clause)
    assert await repo.list(KnowledgeBase.name == "kb") == []


async def test_cannot_choose_or_move_workspace(session, two):
    (_, _, scope_a), (_, ws_b, scope_b), rows = two
    with pytest.raises(ValueError):
        await KnowledgeBaseRepository(session, scope_a).add(name="x", workspace_id=ws_b.id)
    with pytest.raises(ValueError):
        await KnowledgeBaseRepository(session, scope_b).update(
            rows[KnowledgeBaseRepository].id, workspace_id=scope_a.workspace_id)


async def test_scope_requires_ownership(session, two):
    (user_a, ws_a, scope_a), (_, ws_b, _), _ = two
    with pytest.raises(NotInWorkspace):
        await open_scope(session, user_a.id, ws_b.id)
    with pytest.raises(UnscopedQueryError):
        WorkspaceScope(object(), user_a.id, ws_b.id)
    with pytest.raises(TypeError):
        KnowledgeBaseRepository(session, ws_b.id)
    with pytest.raises(TypeError):
        KnowledgeBaseRepository(session)
    with pytest.raises(AttributeError):
        scope_a.workspace_id = ws_b.id
    workspaces = WorkspaceRepository(session, user_a.id)
    assert [w.id for w in await workspaces.list()] == [ws_a.id]
    with pytest.raises(NotInWorkspace):
        await workspaces.require(ws_b.id)
    with pytest.raises(NotInWorkspace):
        await workspaces.delete(ws_b.id)


@pytest.mark.parametrize("statement", [
    select(Chunk),
    select(Chunk.text),
    select(func.count()).select_from(Chunk),
    select(Workspace),
    select(ChunkEmbedding),
    select(select(Chunk.id).subquery()),
    select(Chunk.__table__),
    update(KnowledgeBase).values(name="stolen"),
    delete(KnowledgeBase),
])
async def test_unscoped_orm_queries_are_blocked(session, statement):
    with pytest.raises(UnscopedQueryError):
        await session.execute(statement)


async def test_unscoped_get_and_writes_are_blocked(session, two):
    _, (_, _, scope_b), rows = two
    session.expunge_all()
    with pytest.raises(UnscopedQueryError):
        await session.get(Chunk, rows[ChunkRepository].id)
    session.add(KnowledgeBase(workspace_id=scope_b.workspace_id, name="sneaky"))
    with pytest.raises(UnscopedQueryError):
        await session.flush()


async def test_migration_objects(session):
    names = set(await session.scalars(text("SELECT indexname FROM pg_indexes WHERE schemaname='public'")))
    assert {n for n in names if n.startswith("ix_")} == {
        "ix_workspaces_user_id", "ix_knowledge_bases_workspace_created", "ix_documents_kb_created", "ix_knowledge_bases_parent",
        "ix_chunks_kb_index", "ix_chunks_document_id", "ix_chunks_text_fts", "ix_chunk_embeddings_hnsw",
        "ix_messages_conversation_created", "ix_traces_workspace_created", "ix_traces_workspace_kind_status",
        "ix_evaluation_runs_dataset_created", "ix_refresh_tokens_user_id",
            "ix_password_reset_tokens_user_id", "ix_uploads_user_id", "ix_documents_storage_key"}
    assert await session.scalar(text("SELECT count(*) FROM pg_extension WHERE extname IN ('vector','citext')")) == 2


async def test_zero_padding_keeps_cosine_and_records_dims(session):
    _, _, scope = await make_tenant(session)
    rows = await seed(session, scope)
    stored = await ChunkRepository(session, scope).get_embedding(rows[ChunkRepository].id, "hashed-128")
    assert stored.dims == 128 and len(stored.embedding) == 384

    rng = random.Random(0)
    u, v = ([rng.uniform(-1, 1) for _ in range(128)] for _ in range(2))
    cosine = sum(x * y for x, y in zip(u, v)) / (math.hypot(*u) * math.hypot(*v))
    distance = await session.scalar(
        text("SELECT CAST(:u AS vector) <=> CAST(:v AS vector)"), {"u": str(pad_vector(u)), "v": str(pad_vector(v))})
    assert distance == pytest.approx(1 - cosine, abs=1e-6)
    with pytest.raises(ValueError):
        pad_vector([0.0] * 385)
