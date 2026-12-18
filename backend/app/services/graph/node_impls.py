"""The three language nodes, injectable (tests swap them). All are rule-based (regex, nodes_query.py); no LLM call."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from app.services.graph.nodes_query import classify_query, decompose_query, rewrite_follow_up
from app.services.graph.state import Classification


class Classifier(Protocol):
    def __call__(self, query: str) -> Classification: ...


class Decomposer(Protocol):
    def __call__(self, query: str) -> list[str]: ...


class Rewriter(Protocol):
    def __call__(self, query: str, history: Sequence[Mapping[str, Any]]) -> str | None: ...


@dataclass(frozen=True)
class NodeImpls:
    classify: Classifier = classify_query  # rule-based
    decompose: Decomposer = decompose_query  # rule-based
    rewrite: Rewriter = rewrite_follow_up  # rule-based
