"""Fill chunks.term_freqs / term_count for chunks created before migration 0004.

    python -m app.scripts.backfill_term_stats

Safe to re-run: it only touches chunks whose statistics are still NULL. One workspace at a time, through the
scoped repository. Chunk text is read in small batches, never all at once."""

import asyncio
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.repositories.chunks import ChunkRepository
from app.repositories.scope import open_scope
from app.services.rag.bm25 import term_stats
from app.services.rag.text import tokenize

log = logging.getLogger("backfill_term_stats")
BATCH = 200


async def backfill(maker: async_sessionmaker[AsyncSession], batch: int = BATCH) -> int:
    """Returns how many chunks were filled."""
    async with maker() as db:
        # Listing workspaces is a maintenance query, not user data access (raw SQL, deliberately outside the guard).
        owners = [(r[0], r[1]) for r in (await db.execute(text("SELECT id, user_id FROM workspaces ORDER BY id"))).all()]
    done = 0
    for workspace_id, user_id in owners:
        while True:
            async with maker() as db:
                repo = ChunkRepository(db, await open_scope(db, user_id, workspace_id))
                rows = await repo.missing_term_stats(batch)
                for chunk_id, body in rows:
                    freqs, count = term_stats(tokenize(body))
                    await repo.set_term_stats(chunk_id, freqs, count)
                await db.commit()
            done += len(rows)
            if len(rows) < batch:
                break
    return done


async def main() -> None:
    engine = create_async_engine(get_settings().database_url)
    try:
        total = await backfill(async_sessionmaker(engine, expire_on_commit=False))
    finally:
        await engine.dispose()
    print(f"Filled term statistics for {total} chunk(s).")


if __name__ == "__main__":
    asyncio.run(main())
