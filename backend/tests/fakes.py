"""FAKE encoder for tests. Deterministic, no ML packages. Vectors are NOT meaningful embeddings: any number
produced with this is a FAKE number and must never be reported as a benchmark."""

import hashlib


class FakeEncoder:
    """encode() gives pseudo-random, unnormalised vectors derived from the text (same text, same vector).
    `calls` records every batch it was asked to encode, so tests can check prefixes and batching."""

    def __init__(self, dims: int = 384, scale: float = 3.0):
        self.dims, self.scale = dims, scale
        self.calls: list[list[str]] = []
        self.closed = False

    def _vector(self, text: str) -> list[float]:
        raw = b""
        counter = 0
        while len(raw) < self.dims:
            raw += hashlib.sha256(f"{counter}:{text}".encode("utf-8")).digest()
            counter += 1
        return [(b / 255 - 0.5) * self.scale for b in raw[: self.dims]]

    def encode(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self._vector(t) for t in texts]

    def close(self) -> None:
        self.closed = True


class FakePairScorer:
    """FAKE cross-encoder scorer (7c). Deterministic, no ML packages. The scores are NOT relevance judgements and any
    number produced with this is a FAKE number. `score_fn(query, passage)` overrides the default hash-derived score.
    `calls` records each batch of pairs, so tests can check batching and the 30-candidate cap."""

    def __init__(self, score_fn=None):
        self.score_fn = score_fn
        self.calls: list[list[tuple[str, str]]] = []

    def score(self, pairs: list[tuple[str, str]]) -> list[float]:
        self.calls.append(list(pairs))
        if self.score_fn:
            return [float(self.score_fn(q, p)) for q, p in pairs]
        return [int.from_bytes(hashlib.sha256(f"{q}|{p}".encode("utf-8")).digest()[:4], "big") / 2**32 for q, p in pairs]
