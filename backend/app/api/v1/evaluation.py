"""Datasets and evaluation runs. 404 for anything that is not the caller's; 422 for bad labels."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.scoping import not_found, scope_for, scope_for_workspace
from app.core.deps import get_current_user, get_db
from app.models import EvaluationDataset, EvaluationRun, User
from app.repositories.evaluation import DatasetRepository, RunRepository
from app.repositories.knowledge import KnowledgeBaseRepository
from app.repositories.scope import NotInWorkspace
from app.schemas.evaluation import DatasetCreate, DatasetDetail, DatasetOut, DatasetPatch, RunCreate, RunOut
from app.schemas.rag import merge_config
from app.services.evaluation.labels import validate_questions
from app.services.evaluation.runner import run_evaluation

router = APIRouter(tags=["evaluation"])


@router.get("/workspaces/{workspace_id}/datasets", response_model=list[DatasetOut])
async def list_datasets(
    workspace_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for_workspace(db, user, workspace_id)
    return await DatasetRepository(db, scope).list(order_by=EvaluationDataset.updated_date.desc(), limit=30)


@router.post("/datasets", response_model=DatasetOut, status_code=status.HTTP_201_CREATED)
async def create_dataset(
    body: DatasetCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for_workspace(db, user, body.workspace_id)
    try:
        kb = await KnowledgeBaseRepository(db, scope).require(body.knowledge_base_id)
    except NotInWorkspace:
        raise not_found("KnowledgeBase not found") from None
    questions = await validate_questions(db, scope, kb.id, body.questions)
    now = datetime.now(UTC)
    row = await DatasetRepository(db, scope).add(
        knowledge_base_id=kb.id, name=body.name, description=body.description, questions=questions,
        created_date=now, updated_date=now)
    await db.commit()
    return row


@router.get("/datasets/{dataset_id}", response_model=DatasetDetail)
async def get_dataset(
    dataset_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for(db, user, EvaluationDataset, dataset_id)
    dataset = await DatasetRepository(db, scope).require(dataset_id)
    runs = await RunRepository(db, scope).list(EvaluationRun.dataset_id == dataset_id, limit=30)
    kb = await KnowledgeBaseRepository(db, scope).get(dataset.knowledge_base_id)
    return {"dataset": dataset, "runs": runs, "kb": kb}


@router.patch("/datasets/{dataset_id}", response_model=DatasetOut)
async def patch_dataset(
    dataset_id: uuid.UUID, body: DatasetPatch, user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    scope = await scope_for(db, user, EvaluationDataset, dataset_id)
    repo = DatasetRepository(db, scope)
    dataset = await repo.require(dataset_id)
    changes = body.model_dump(exclude_unset=True, exclude={"questions"})
    if "name" in changes and changes["name"] is None:
        raise HTTPException(422, "name cannot be null")
    if "description" in changes and changes["description"] is None:
        raise HTTPException(422, "description cannot be null")
    if "questions" in body.model_fields_set:
        if body.questions is None:
            raise HTTPException(422, "questions cannot be null")
        changes["questions"] = await validate_questions(db, scope, dataset.knowledge_base_id, body.questions)
    row = await repo.update(dataset_id, updated_date=datetime.now(UTC), **changes)
    await db.commit()
    return row


@router.delete("/datasets/{dataset_id}")
async def delete_dataset(
    dataset_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    scope = await scope_for(db, user, EvaluationDataset, dataset_id)
    await DatasetRepository(db, scope).delete(dataset_id)  # runs go with it (FK cascade)
    await db.commit()
    return {"ok": True}


@router.post("/datasets/{dataset_id}/runs", response_model=RunOut, status_code=status.HTTP_201_CREATED)
async def create_run(
    dataset_id: uuid.UUID, body: RunCreate, user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    scope = await scope_for(db, user, EvaluationDataset, dataset_id)
    dataset = await DatasetRepository(db, scope).require(dataset_id)
    kb = await KnowledgeBaseRepository(db, scope).require(dataset.knowledge_base_id)
    asked = body.config.embedding_model if body.config and "embedding_model" in body.config.model_fields_set else None
    if asked is not None and asked != kb.embedding_model:
        raise HTTPException(422,
                            "This knowledge base is indexed with a different embedding model; "
                            "evaluation uses the knowledge base's active model only.")
    config = {**merge_config(None, body.config), "embedding_model": kb.embedding_model}
    run = await run_evaluation(db, scope, dataset, kb, config, name=body.name, llm_eval=body.llm_eval)
    await db.commit()
    return run


@router.delete("/runs/{run_id}")
async def delete_run(run_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    scope = await scope_for(db, user, EvaluationRun, run_id)
    await RunRepository(db, scope).delete(run_id)
    await db.commit()
    return {"ok": True}
