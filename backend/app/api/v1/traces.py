import math
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.scoping import scope_for, scope_for_workspace
from app.core.deps import get_current_user, get_db
from app.models import Trace, User
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.traces import TraceRepository
from app.schemas.trace import TraceDetail, TraceOut, TraceStats

router = APIRouter(tags=["traces"])


@router.get("/workspaces/{workspace_id}/traces", response_model=list[TraceOut])
async def list_traces(
    workspace_id: uuid.UUID,
    kind: Literal["assistant", "studio", "evaluation"] | None = None,
    status: Literal["ok", "warning", "error"] | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    scope = await scope_for_workspace(db, user, workspace_id)
    where = [c for c, wanted in ((Trace.kind == kind, kind), (Trace.status == status, status)) if wanted]
    return await TraceRepository(db, scope).list(*where, limit=limit, offset=offset)


@router.get("/workspaces/{workspace_id}/traces/stats", response_model=TraceStats)
async def trace_stats(
    workspace_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for_workspace(db, user, workspace_id)
    traces = TraceRepository(db, scope)
    recent = await traces.list(limit=100)
    timed = [t for t in recent if (t.total_ms or 0) > 0]

    def mean(field: str) -> int:  # JS Math.round, as legacy
        return math.floor(sum(getattr(t, field) or 0 for t in timed) / len(timed) + 0.5) if timed else 0

    return {
        "total": await traces.count(), "errors": await traces.count(Trace.status == "error"),
        "warnings": await traces.count(Trace.status == "warning"), "avg_total_ms": mean("total_ms"),
        "avg_retrieval_ms": mean("retrieval_ms"), "retries": sum(t.retries or 0 for t in recent),
    }


@router.get("/traces/{trace_id}", response_model=TraceDetail)
async def get_trace(trace_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    scope = await scope_for(db, user, Trace, trace_id)
    trace = await TraceRepository(db, scope).require(trace_id)
    kb = await KnowledgeBaseRepository(db, scope).get(trace.knowledge_base_id) if trace.knowledge_base_id else None
    return {"trace": trace, "kb": kb}
