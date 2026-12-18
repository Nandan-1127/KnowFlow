"""Remove uploads that no document uses.

    python -m scripts.cleanup_orphans                    # dry run (the default): only lists what it would remove
    python -m scripts.cleanup_orphans --hours 48         # age limit, default 24
    python -m scripts.cleanup_orphans --no-dry-run       # really delete

Two kinds of leftovers, both only if older than --hours (so an upload that is about to become a document is safe):
  1. `uploads` rows with no document pointing at their storage_key, and their file.
  2. Files in the storage folder that no `uploads` row and no document refers to (for example after a failed
     delete, or an interrupted save: `<key>.part`).
Database rows are deleted and committed first, then the file. Chunks and documents are never touched.
A maintenance script: it lists uploads with raw SQL outside the workspace guard, like app.scripts.backfill_term_stats."""

import argparse
import asyncio
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.services.storage.local import LocalStorage

_STRAY = re.compile(r"[0-9a-f]{32}(\.part)?")  # what LocalStorage writes; anything else in the folder is left alone


@dataclass
class Report:
    dry_run: bool
    upload_rows: list[tuple[str, str]] = field(default_factory=list)  # (id, storage_key)
    stray_files: list[str] = field(default_factory=list)
    removed_rows: int = 0
    removed_files: int = 0


async def cleanup(maker: async_sessionmaker[AsyncSession], root: Path, hours: float = 24, dry_run: bool = True,
                  now: datetime | None = None) -> Report:
    cutoff = (now or datetime.now(UTC)) - timedelta(hours=hours)
    report = Report(dry_run=dry_run)
    async with maker() as db:
        rows = (await db.execute(text(
            "SELECT u.id, u.storage_key FROM uploads u WHERE u.created_date < :cutoff "
            "AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.storage_key = u.storage_key) ORDER BY u.created_date"),
            {"cutoff": cutoff})).all()
        report.upload_rows = [(str(r[0]), r[1]) for r in rows]
        known = {r[0] for r in (await db.execute(text("SELECT storage_key FROM uploads"))).all()}
        known |= {r[0] for r in (await db.execute(text("SELECT storage_key FROM documents WHERE storage_key IS NOT NULL"))).all()}
        if not dry_run and rows:
            await db.execute(text("DELETE FROM uploads WHERE id = ANY(CAST(:ids AS uuid[]))"),
                             {"ids": [r[0] for r in report.upload_rows]})
            await db.commit()
            report.removed_rows = len(rows)

    root = Path(root)
    storage = LocalStorage(root)
    for _, key in report.upload_rows:
        if dry_run:
            continue
        report.removed_files += int(storage.delete(key))
    if root.is_dir():
        for path in sorted(root.iterdir()):
            if not path.is_file() or not _STRAY.fullmatch(path.name):
                continue
            if path.name in known:  # still referenced by an upload row or a document
                continue
            if path.stat().st_mtime >= cutoff.timestamp():
                continue
            report.stray_files.append(path.name)
            if not dry_run:
                path.unlink(missing_ok=True)
                report.removed_files += 1
    return report


def format_report(report: Report) -> str:
    verb = "would remove" if report.dry_run else "removed"
    lines = [f"{'DRY RUN: ' if report.dry_run else ''}{verb} {len(report.upload_rows)} upload row(s) and their files, "
             f"{len(report.stray_files)} stray file(s)."]
    lines += [f"  upload {i}  {key}" for i, key in report.upload_rows]
    lines += [f"  stray file {name}" for name in report.stray_files]
    if report.dry_run and (report.upload_rows or report.stray_files):
        lines.append("Nothing was deleted. Run again with --no-dry-run to delete.")
    return "\n".join(lines)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--hours", type=float, default=24, help="only remove items older than this (default 24)")
    parser.add_argument("--dry-run", action=argparse.BooleanOptionalAction, default=True,
                        help="default on: list only. Use --no-dry-run to delete")
    args = parser.parse_args()
    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    try:
        report = await cleanup(async_sessionmaker(engine, expire_on_commit=False), settings.storage_path,
                               hours=args.hours, dry_run=args.dry_run)
    finally:
        await engine.dispose()
    print(format_report(report))


if __name__ == "__main__":
    asyncio.run(main())
