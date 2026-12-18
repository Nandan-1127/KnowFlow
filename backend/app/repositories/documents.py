from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document
from app.repositories.base import ScopedRepository
from app.repositories.scope import MARK, OPTION

INTERRUPTED_MESSAGE = "Processing was interrupted by a server restart. Use reprocess to try again."


class DocumentRepository(ScopedRepository[Document]):
    model = Document


async def fail_interrupted_documents(session: AsyncSession) -> int:
    """Startup maintenance, deliberately across all workspaces: a document still 'processing' when the
    server starts lost its background task, so it is marked failed. Returns how many were changed."""
    stmt = (
        update(Document)
        .where(Document.status == "processing")
        .values(status="failed", error=INTERRUPTED_MESSAGE)
        .execution_options(**{OPTION: MARK})
    )
    result = await session.execute(stmt)
    await session.commit()
    return result.rowcount or 0
