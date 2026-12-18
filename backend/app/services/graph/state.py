"""State of one query run and its trace records, with the legacy field names."""

from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict


class Classification(TypedDict):
    intent: Literal["factual", "conversational", "comparative", "multi_hop", "procedural", "definition"]
    complexity: Literal["none", "low", "medium", "high"]
    route: Literal["direct", "decompose", "single"]
    tokens: int
    signals: list[str]


class TraceNode(TypedDict):
    id: str  # node name; retries are suffixed, e.g. retrieve_retry_1
    label: str
    status: Literal["ok", "skipped", "error"]
    duration_ms: int
    detail: str | None
    transition: str | None  # next node; None on finalize


@dataclass
class GraphState:
    original_query: str
    query: str  # current query: may be replaced by the follow-up rewrite or the retry rewrite
    rewritten: bool = False  # follow-up rewrite only
    subqueries: list[str] = field(default_factory=list)
    retries: int = 0
    classification: Classification | None = None
    assessment: dict[str, Any] | None = None  # top_score, coverage, sufficient, evidence_count
    nodes: list[TraceNode] = field(default_factory=list)
