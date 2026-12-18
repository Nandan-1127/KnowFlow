"""Text helpers shared by retrieval. The tokenizer is the one from 6a (`embeddings_hashed`), which is a
line-for-line port of legacy `text.server.js`; it is re-exported here so retrieval code has one import
point and the tokenizer exists only once. Pure, no DB."""

import math

from app.services.rag.embeddings_hashed import DEFAULT_MODEL, STOPWORDS, embed_text, normalize, stem, tokenize

__all__ = ["DEFAULT_MODEL", "STOPWORDS", "embed_query", "js_round", "normalize", "stem", "tokenize"]


def js_round(x: float) -> float:
    """JS Math.round: halves round up (Python's round() rounds halves to even)."""
    return float(math.floor(x + 0.5))


def embed_query(query: object, model_id: str = DEFAULT_MODEL) -> list[float]:
    """Legacy embedQuery: embed the stopword-stripped, stemmed tokens (fall back to the raw text)."""
    cleaned = " ".join(tokenize(query))
    return embed_text(cleaned or ("" if query is None else str(query)), model_id)
