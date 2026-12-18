"""Pipeline Studio experiments. 404 for anything that is not the caller's; 422 for 1 or 5+ variants."""

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1.scoping import not_found, scope_for, scope_for_workspace
from app.core.deps import get_current_user, get_db, session_factory
from app.models import Experiment, User
from app.repositories.experiments import ExperimentRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.scope import NotInWorkspace, WorkspaceScope
from app.schemas.experiment import ExperimentCreate, ExperimentDetail, ExperimentOut
from app.services.storage import Storage, get_storage
from app.services.studio.experiments import create_experiment, experiment_status, trace_id_for

router = APIRouter(tags=["experiments"])


async def _out(db: AsyncSession, scope: WorkspaceScope, row: Experiment, *, with_trace: bool = True) -> ExperimentOut:
    return ExperimentOut(
        id=row.id, workspace_id=row.workspace_id, knowledge_base_id=row.knowledge_base_id, name=row.name,
        query=row.query, status=experiment_status(row.results), configs=row.configs, results=row.results,
        best_variant=row.best_variant, total_ms=row.total_ms, notes=row.notes, created_date=row.created_date,
        trace_id=await trace_id_for(db, scope, row.id) if with_trace else None)


@router.post("/experiments", response_model=ExperimentOut, status_code=status.HTTP_201_CREATED)
async def post_experiment(
    body: ExperimentCreate, background: BackgroundTasks, user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db), maker: async_sessionmaker[AsyncSession] = Depends(session_factory),
    storage: Storage = Depends(get_storage),
):
    scope = await scope_for_workspace(db, user, body.workspace_id)
    try:
        row = await create_experiment(db, scope, user.id, maker, storage, body, background)
    except NotInWorkspace:
        raise not_found("KnowledgeBase not found") from None
    # still preparing: no trace exists yet, and no further query may leave this session's transaction open while the
    # background task works (the tests share one connection, and it would roll that work back)
    return await _out(db, scope, row, with_trace=experiment_status(row.results) != "preparing")


@router.get("/workspaces/{workspace_id}/experiments", response_model=list[ExperimentOut])
async def list_experiments(
    workspace_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for_workspace(db, user, workspace_id)
    rows = await ExperimentRepository(db, scope).list(order_by=Experiment.created_date.desc(), limit=30)
    return [await _out(db, scope, row, with_trace=False) for row in rows]


@router.get("/experiments/{experiment_id}", response_model=ExperimentDetail)
async def get_experiment(
    experiment_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for(db, user, Experiment, experiment_id)
    row = await ExperimentRepository(db, scope).require(experiment_id)
    return {"experiment": await _out(db, scope, row), "kb": await KnowledgeBaseRepository(db, scope).get(row.knowledge_base_id)}


@router.delete("/experiments/{experiment_id}")
async def delete_experiment(
    experiment_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for(db, user, Experiment, experiment_id)
    await ExperimentRepository(db, scope).delete(experiment_id)
    await db.commit()
    return {"ok": True}
