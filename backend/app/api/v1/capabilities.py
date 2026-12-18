"""GET /capabilities: what this server can do right now.

It checks importability only (importlib.util.find_spec on top-level names never runs the package) and never loads or
downloads a model. "available" means the package is installed; a model that is not yet cached still downloads on first
use, and the call fails with the install/connection hint if it cannot (there is no fallback)."""

import importlib.util

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.deps import get_current_user
from app.models import User
from app.services.llm.provider import LLMClient
from app.services.rag.embeddings import REGISTRY
from app.services.rag.rerank_types import RERANKERS

router = APIRouter(tags=["capabilities"])

ML_PACKAGES = ("sentence_transformers", "torch")


class Capabilities(BaseModel):
    ml_installed: bool
    semantic_models_available: list[str]
    rerankers_available: list[str]
    llm_configured: bool


def ml_installed() -> bool:
    try:
        return all(importlib.util.find_spec(name) is not None for name in ML_PACKAGES)
    except (ImportError, ValueError):  # a broken install is reported as "not installed", never raised
        return False


@router.get("/capabilities", response_model=Capabilities)
async def capabilities(user: User = Depends(get_current_user)) -> Capabilities:
    ml = ml_installed()
    return Capabilities(
        ml_installed=ml,
        semantic_models_available=[m.id for m in REGISTRY.values() if m.family == "semantic"] if ml else [],
        rerankers_available=[r for r in RERANKERS if ml or r != "cross-encoder"],
        llm_configured=LLMClient.from_settings().is_configured(),
    )
