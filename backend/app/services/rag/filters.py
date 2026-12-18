"""Metadata filters as SQL clauses on `Chunk` columns, matching legacy `filterChunks` (retrieval.server.js):

- document_ids: empty means no filter (not "match nothing"); empty values are dropped.
- section: trimmed, case-insensitive SUBSTRING match; a chunk with no section never matches a non-empty filter.
- page_min / page_max: inclusive; a chunk with no page counts as page 0; a bound of 0 or None means no bound
  (legacy `Number(x) || null`).
Pure: builds clauses only, no query is run here."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func

from app.models import Chunk


@dataclass(frozen=True)
class ChunkFilters:
    document_ids: tuple[uuid.UUID, ...] = ()
    section: str = ""
    page_min: int | None = None
    page_max: int | None = None


def make_filters(
    document_ids: Iterable[uuid.UUID | str | None] | None = None,
    section: str | None = None,
    page_min: int | None = None,
    page_max: int | None = None,
) -> ChunkFilters:
    ids = tuple(i if isinstance(i, uuid.UUID) else uuid.UUID(str(i)) for i in (document_ids or ()) if i)
    return ChunkFilters(ids, (section or "").strip(), page_min or None, page_max or None)


def filter_clauses(filters: ChunkFilters | None) -> list[Any]:
    if filters is None:
        return []
    clauses: list[Any] = []
    if filters.document_ids:
        clauses.append(Chunk.document_id.in_(list(filters.document_ids)))
    section = filters.section.strip().lower()
    if section:
        # strpos, not LIKE: no wildcard escaping, and "%" or "_" in the filter are plain characters
        clauses.append(func.strpos(func.lower(func.coalesce(Chunk.section, "")), section) > 0)
    if filters.page_min:
        clauses.append(func.coalesce(Chunk.page, 0) >= filters.page_min)
    if filters.page_max:
        clauses.append(func.coalesce(Chunk.page, 0) <= filters.page_max)
    return clauses
