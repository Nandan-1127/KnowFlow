import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1 import (
    auth,
    capabilities,
    chunks,
    conversations,
    documents,
    evaluation,
    experiments,
    health,
    knowledge_bases,
    stats,
    traces,
    uploads,
    workspaces,
)
from app.core.config import get_settings
from app.core.deps import session_factory
from app.core.security import check_secret
from app.core.upload_limit import UploadSizeLimit
from app.repositories.documents import fail_interrupted_documents
from app.repositories.knowledge import reset_interrupted_embedding_jobs


@asynccontextmanager
async def lifespan(_: FastAPI):
    check_secret()  # fail at startup, not at the first login
    try:  # a document left 'processing' by a crash or restart lost its background task
        async with session_factory()() as session:
            if count := await fail_interrupted_documents(session):
                logging.getLogger("uvicorn.error").warning("Marked %s interrupted document(s) as failed", count)
            if count := await reset_interrupted_embedding_jobs(session):
                logging.getLogger("uvicorn.error").warning("Cleared %s interrupted embedding job(s)", count)
    except Exception:  # noqa: BLE001 - the API can still serve (e.g. /health) without the database
        logging.getLogger("uvicorn.error").exception("Could not check for interrupted documents")
    yield


app = FastAPI(title=get_settings().app_name, lifespan=lifespan)
app.add_middleware(UploadSizeLimit)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(workspaces.router)
app.include_router(uploads.router)
app.include_router(knowledge_bases.router)
app.include_router(documents.router)
app.include_router(chunks.router)
app.include_router(conversations.router)
app.include_router(traces.router)
app.include_router(evaluation.router)
app.include_router(experiments.router)
app.include_router(stats.router)
app.include_router(capabilities.router)
