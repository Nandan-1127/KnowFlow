"""Workspace stats for the Overview page. Counts exclude shadow KBs."""

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.schemas.knowledge import KnowledgeBaseOut
from app.schemas.trace import TraceOut


class StatsCounts(BaseModel):
    knowledge_bases: int
    documents: int
    chunks: int
    conversations: int
    experiments: int
    datasets: int
    runs: int  # evaluation runs: asked for in the 10f prompt, not in the spec list
    traces: int


class RecentExperiment(BaseModel):
    id: uuid.UUID
    name: str | None
    query: str
    status: str  # preparing | completed | failed (derived)
    best_variant: str | None
    variant_count: int
    total_ms: int | None
    created_date: datetime


class WorkspaceStats(BaseModel):
    counts: StatsCounts
    avg_latency: int  # ms: mean total_ms (> 0 only) over the last 20 traces, 0 when there are none
    recent_traces: list[TraceOut]
    recent_experiments: list[RecentExperiment]
    recent_knowledge_bases: list[KnowledgeBaseOut]
