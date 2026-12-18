from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KnowledgeBase
from app.repositories.base import ScopedRepository
from app.repositories.scope import MARK, OPTION

INTERRUPTED_EMBEDDING_MESSAGE = "Embedding was interrupted by a server restart. Start it again."


class KnowledgeBaseRepository(ScopedRepository[KnowledgeBase]):
    model = KnowledgeBase

    async def list_visible(self, **kwargs):
        """Normal KBs only: shadow KBs never appear in lists."""
        return await self.list(KnowledgeBase.is_shadow.is_(False), **kwargs)

    async def count_visible(self) -> int:
        """What workspace stats must count: shadows excluded."""
        return await self.count(KnowledgeBase.is_shadow.is_(False))


async def reset_interrupted_embedding_jobs(session: AsyncSession) -> int:
    """Startup maintenance, deliberately across all workspaces: a KB still marked as embedding when the server starts
    lost its background task. The job is cleared and the reason recorded. Returns how many were changed."""
    stmt = (
        update(KnowledgeBase)
        .where(KnowledgeBase.embedding_target.is_not(None))
        .values(embedding_target=None, embedding_error=INTERRUPTED_EMBEDDING_MESSAGE)
        .execution_options(**{OPTION: MARK})
    )
    result = await session.execute(stmt)
    await session.commit()
    return result.rowcount or 0
