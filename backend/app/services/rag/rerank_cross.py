"""'cross-encoder' reranker: cross-encoder/ms-marco-MiniLM-L-6-v2, a real neural model.

- Lazy: sentence-transformers is imported and the model loaded on first use only.
- Reranks at most the first MAX_CANDIDATES (30) candidates, scoring them in batches of BATCH_SIZE (16).
  Candidates beyond 30 are NOT scored and NOT returned (callers should pass at most 30).
- latency_ms = total scoring time for the call; model loading is excluded and happens before the timer starts.
- The scorer is injectable (tests use a FAKE). There is NO fallback to the heuristic: a missing package or a model
  that will not load raises the same clear MissingMLPackage / ModelLoadError as the 7a embeddings.
- The score is the model's raw relevance output; its scale depends on the sentence-transformers version, so only
  the ORDER is meaningful across versions.
"""

import os
import time
from collections.abc import Callable, Sequence
from typing import Protocol

from app.core.config import get_settings
from app.services.rag.embeddings import INSTALL_HELP, MissingMLPackage, ModelLoadError
from app.services.rag.rerank_types import CROSS_LABEL, RerankCandidate, RerankHit, RerankResult

LABEL = CROSS_LABEL
HF_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"
MAX_CANDIDATES = 30
BATCH_SIZE = 16

_INSTALL_STEPS = INSTALL_HELP.split("\n", 1)[1]
CROSS_INSTALL_HELP = (
    "The 'sentence-transformers' package is not installed, so the cross-encoder reranker is unavailable "
    f"(there is no silent fallback to the heuristic).\n{_INSTALL_STEPS}"
)


class PairScorer(Protocol):
    """Scores (query, passage) pairs: one float per pair, higher = more relevant."""

    def score(self, pairs: list[tuple[str, str]]) -> list[float]: ...


ScorerFactory = Callable[[], PairScorer]


class SentenceTransformerPairScorer:
    """Real scorer. Imports sentence-transformers only when constructed."""

    def __init__(self) -> None:
        settings = get_settings()
        if settings.hf_home:  # must be set before huggingface_hub is imported
            os.environ["HF_HOME"] = settings.hf_home
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as exc:
            raise MissingMLPackage(CROSS_INSTALL_HELP) from exc
        try:
            self._model = CrossEncoder(HF_NAME, device="cpu")
        except Exception as exc:  # noqa: BLE001 - offline, disk, bad cache...: one clear message for the user
            raise ModelLoadError(
                f"Could not load the cross-encoder model '{HF_NAME}' ({type(exc).__name__}). It is downloaded on "
                f"first use: check the internet connection and the HF_HOME folder.\n{CROSS_INSTALL_HELP}"
            ) from exc

    def score(self, pairs: list[tuple[str, str]]) -> list[float]:
        out = self._model.predict(pairs, batch_size=max(1, len(pairs)), convert_to_numpy=True)
        return [float(x) for x in out]


class CrossEncoderReranker:
    def __init__(self, scorer_factory: ScorerFactory | None = None, batch_size: int = BATCH_SIZE,
                 max_candidates: int = MAX_CANDIDATES):
        self._factory = scorer_factory or SentenceTransformerPairScorer
        self._scorer: PairScorer | None = None
        self.batch_size = max(1, batch_size)
        self.max_candidates = max(1, max_candidates)

    @property
    def loaded(self) -> bool:
        return self._scorer is not None

    def _scorer_ready(self) -> PairScorer:
        if self._scorer is None:
            self._scorer = self._factory()  # raises MissingMLPackage / ModelLoadError; never swallowed
        return self._scorer

    def rerank(self, query: str, candidates: Sequence[RerankCandidate]) -> RerankResult:
        scorer = self._scorer_ready()
        used = list(candidates)[: self.max_candidates]
        started = time.perf_counter()
        scores: list[float] = []
        for start in range(0, len(used), self.batch_size):
            batch = [(query, c.text) for c in used[start : start + self.batch_size]]
            got = scorer.score(batch)
            if len(got) != len(batch):
                raise ValueError(f"The scorer returned {len(got)} scores for {len(batch)} pairs.")
            scores.extend(float(s) for s in got)
        order = sorted(range(len(used)), key=lambda i: -scores[i])  # stable: ties keep retrieval order
        hits = [RerankHit(used[i].chunk_id, i + 1, new, scores[i]) for new, i in enumerate(order, 1)]
        return RerankResult(LABEL, hits, (time.perf_counter() - started) * 1000)


_reranker: CrossEncoderReranker | None = None


def get_cross_reranker() -> CrossEncoderReranker:
    global _reranker
    if _reranker is None:
        _reranker = CrossEncoderReranker()
    return _reranker


def set_scorer_factory(factory: ScorerFactory | None) -> None:
    """Tests: install a fake scorer for the process-wide reranker (None restores the real one)."""
    global _reranker
    _reranker = CrossEncoderReranker(factory) if factory else None
