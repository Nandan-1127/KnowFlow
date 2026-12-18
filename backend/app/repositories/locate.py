"""Finds which workspace a KB or document lives in, but only if the workspace belongs to the user.

Routes like GET /knowledge-bases/{id} carry no workspace id. This is the one place that looks a row up
without a scope; it joins to workspaces.user_id, so another user's id gives None. The caller then opens a
normal scope (open_scope) and uses the scoped repositories for everything else.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, Document, EvaluationDataset, EvaluationRun, Experiment, KnowledgeBase, Trace, Workspace
from app.repositories.scope import MARK, OPTION

LOCATABLE = (KnowledgeBase, Document, Conversation, Trace, EvaluationDataset, EvaluationRun, Experiment)


async def workspace_of(session: AsyncSession, user_id: uuid.UUID, model: type, id: uuid.UUID) -> uuid.UUID | None:
    if model not in LOCATABLE:
        raise ValueError("model cannot be located by id")
    stmt = (
        select(model.workspace_id)
        .join(Workspace, Workspace.id == model.workspace_id)
        .where(model.id == id, Workspace.user_id == user_id)
        .execution_options(**{OPTION: MARK})
    )
    return await session.scalar(stmt)
