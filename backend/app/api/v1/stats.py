"""GET /workspaces/{id}/stats. Counts are SQL aggregates; only small recent lists are loaded.
Shadow KBs are left out of every count: documents and chunks are counted outside the shadow KB ids."""

import math
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.scoping import scope_for_workspace
from app.core.deps import get_current_user, get_db
from app.models import Chunk, Document, Experiment, KnowledgeBase, User
from app.repositories.chunks import ChunkRepository
from app.repositories.conversations import ConversationRepository
from app.repositories.documents import DocumentRepository
from app.repositories.evaluation import DatasetRepository, RunRepository
from app.repositories.experiments import ExperimentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.traces import TraceRepository
from app.schemas.stats import WorkspaceStats
from app.services.studio.experiments import experiment_status

router = APIRouter(tags=["stats"])


@router.get("/workspaces/{workspace_id}/stats", response_model=WorkspaceStats)
async def workspace_stats(
    workspace_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for_workspace(db, user, workspace_id)
    kbs, traces = KnowledgeBaseRepository(db, scope), TraceRepository(db, scope)
    shadow_ids = [kb.id for kb in await kbs.list(KnowledgeBase.is_shadow.is_(True))]  # a handful of rows, no text
    documents = await DocumentRepository(db, scope).count(Document.knowledge_base_id.not_in(shadow_ids))
    chunks = await ChunkRepository(db, scope).count(Chunk.knowledge_base_id.not_in(shadow_ids))
    counts = {
        "knowledge_bases": await kbs.count_visible(), "documents": documents, "chunks": chunks,
        "conversations": await ConversationRepository(db, scope).count(),
        "experiments": await ExperimentRepository(db, scope).count(),
        "datasets": await DatasetRepository(db, scope).count(), "runs": await RunRepository(db, scope).count(),
        "traces": await traces.count(),
    }
    last = await traces.list(limit=20)
    timed = [t.total_ms for t in last if (t.total_ms or 0) > 0]
    recent = await ExperimentRepository(db, scope).list(order_by=Experiment.created_date.desc(), limit=3)
    return {
        "counts": counts,
        "avg_latency": math.floor(sum(timed) / len(timed) + 0.5) if timed else 0,
        "recent_traces": last[:5],
        "recent_experiments": [
            {"id": e.id, "name": e.name, "query": e.query, "status": experiment_status(e.results),
             "best_variant": e.best_variant, "variant_count": len(e.results), "total_ms": e.total_ms,
             "created_date": e.created_date} for e in recent],
        "recent_knowledge_bases": await kbs.list_visible(order_by=KnowledgeBase.updated_date.desc(), limit=4),
    }
