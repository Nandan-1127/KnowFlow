"""Embedding registry. Pure Python: no database, and no ML package is imported until a real
semantic model is first used.

Three entries:
  hashed-128       the HEURISTIC feature-hashing vectors (embeddings_hashed.py), 128 dims. Not a neural model.
  semantic-minilm  sentence-transformers/all-MiniLM-L6-v2, 384 dims (real neural model, needs the `ml` extra).
  semantic-bge     BAAI/bge-small-en-v1.5, 384 dims, queries get a retrieval prefix (documents never do).

Every vector is L2-normalised and zero-padded to STORED_DIMS (384), the size of the database column; `dims` is the
real size. At most ONE semantic model is held in memory: switching unloads the old one (and runs gc) first.
Encoders come from an injectable factory so tests can use a fake and never load a model.
"""

import gc
import os
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import NamedTuple, Protocol

from app.core.config import get_settings
from app.services.rag.embeddings_hashed import embed_text as hashed_embed_text
from app.services.rag.text import embed_query as hashed_embed_query

STORED_DIMS = 384  # must equal repositories.chunks.VECTOR_DIMS (kept here so this module stays DB-free)

INSTALL_HELP = (
    "The 'sentence-transformers' package is not installed, so semantic embeddings are unavailable.\n"
    "Install the CPU-only PyTorch build first, then the optional extra:\n"
    "  pip install torch --index-url https://download.pytorch.org/whl/cpu\n"
    '  pip install -e ".[ml]"'
)


class ModelLoadError(RuntimeError):
    """A semantic model could not be loaded. The message is safe to show the user and holds the install hint."""


class MissingMLPackage(ModelLoadError):
    """sentence-transformers (or torch) is not installed. The message contains the install commands."""


class Encoder(Protocol):
    """Turns already-prefixed texts into raw vectors of the model's real size (any scale; the registry normalises)."""

    def encode(self, texts: list[str]) -> list[list[float]]: ...


@dataclass(frozen=True)
class ModelSpec:
    id: str
    dims: int
    family: str  # "hashed" | "semantic"
    hf_name: str = ""
    query_prefix: str = ""  # applied to queries only


REGISTRY: dict[str, ModelSpec] = {
    "hashed-128": ModelSpec("hashed-128", 128, "hashed"),
    "semantic-minilm": ModelSpec("semantic-minilm", 384, "semantic", "sentence-transformers/all-MiniLM-L6-v2"),
    "semantic-bge": ModelSpec(
        "semantic-bge", 384, "semantic", "BAAI/bge-small-en-v1.5",
        query_prefix="Represent this sentence for searching relevant passages: ",
    ),
}

EncoderFactory = Callable[[ModelSpec], Encoder]


class DocumentEmbeddings(NamedTuple):
    vectors: list[list[float]]  # one per text, L2-normalised, zero-padded to STORED_DIMS
    dims: int  # the real dimension (before padding)


class QueryEmbedding(NamedTuple):
    vector: list[float]
    dims: int


def get_spec(model_id: str) -> ModelSpec:
    try:
        return REGISTRY[model_id]
    except KeyError:
        raise ValueError(f"Unknown embedding model '{model_id}'. Known: {', '.join(REGISTRY)}.") from None


def l2_normalise(vector: Sequence[float]) -> list[float]:
    norm = sum(x * x for x in vector) ** 0.5
    return [float(x) / norm for x in vector] if norm else [float(x) for x in vector]  # a zero vector stays zero


def pad(vector: Sequence[float]) -> list[float]:
    if not 0 < len(vector) <= STORED_DIMS:
        raise ValueError(f"vector must have 1..{STORED_DIMS} dims, got {len(vector)}")
    return list(vector) + [0.0] * (STORED_DIMS - len(vector))


class SentenceTransformerEncoder:
    """Real encoder. Imports sentence-transformers only when constructed (i.e. when the model is first needed)."""

    def __init__(self, spec: ModelSpec):
        settings = get_settings()
        if settings.hf_home:  # must be set before huggingface_hub is imported
            os.environ["HF_HOME"] = settings.hf_home
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise MissingMLPackage(INSTALL_HELP) from exc
        try:
            self._model = SentenceTransformer(spec.hf_name, device="cpu")
        except Exception as exc:  # noqa: BLE001 - offline, disk, bad cache...: one clear message for the user
            raise ModelLoadError(
                f"Could not load the embedding model '{spec.hf_name}' ({type(exc).__name__}). It is downloaded on first "
                f"use: check the internet connection and the HF_HOME folder.\n{INSTALL_HELP}"
            ) from exc

    def encode(self, texts: list[str]) -> list[list[float]]:
        out = self._model.encode(texts, batch_size=max(1, len(texts)), convert_to_numpy=True, normalize_embeddings=False)
        return [[float(x) for x in row] for row in out]


def default_encoder_factory(spec: ModelSpec) -> Encoder:
    return SentenceTransformerEncoder(spec)


class EmbeddingRegistry:
    def __init__(self, factory: EncoderFactory | None = None, batch_size: int | None = None):
        self._factory = factory or default_encoder_factory
        self._batch_size = batch_size
        self._lock = threading.RLock()
        self._loaded_id: str | None = None
        self._encoder: Encoder | None = None

    @property
    def batch_size(self) -> int:
        return max(1, self._batch_size or get_settings().embed_batch_size)

    @property
    def loaded_model(self) -> str | None:
        """The semantic model currently held in memory, or None."""
        return self._loaded_id

    def unload(self) -> None:
        with self._lock:
            encoder, self._encoder, self._loaded_id = self._encoder, None, None
            close = getattr(encoder, "close", None)
            if callable(close):
                close()
            del encoder
            gc.collect()

    def _encoder_for(self, spec: ModelSpec) -> Encoder:
        if self._loaded_id != spec.id:
            self.unload()  # free the old model BEFORE loading the new one, so two never coexist
            self._encoder = self._factory(spec)
            self._loaded_id = spec.id
        assert self._encoder is not None
        return self._encoder

    def _encode(self, spec: ModelSpec, texts: list[str]) -> list[list[float]]:
        if spec.family == "hashed":
            raise AssertionError("hashed vectors are not encoded here")
        with self._lock:
            encoder = self._encoder_for(spec)
            vectors: list[list[float]] = []
            step = self.batch_size
            for start in range(0, len(texts), step):
                batch = encoder.encode(texts[start : start + step])
                if len(batch) != len(texts[start : start + step]):
                    raise ValueError("encoder returned a different number of vectors than texts")
                vectors.extend(batch)
        for v in vectors:
            if len(v) != spec.dims:
                raise ValueError(f"model '{spec.id}' should give {spec.dims} dims, the encoder gave {len(v)}")
        return vectors

    def embed_documents(self, model_id: str, texts: Sequence[str]) -> DocumentEmbeddings:
        spec = get_spec(model_id)
        items = [str(t) for t in texts]
        if spec.family == "hashed":
            raw = [hashed_embed_text(t, spec.id) for t in items]
        else:
            raw = self._encode(spec, items) if items else []  # documents: never prefixed
        return DocumentEmbeddings([pad(l2_normalise(v)) for v in raw], spec.dims)

    def embed_query(self, model_id: str, text: str) -> QueryEmbedding:
        spec = get_spec(model_id)
        if spec.family == "hashed":
            raw = hashed_embed_query(text, spec.id)  # legacy embedQuery: stopwords removed, stemmed
        else:
            raw = self._encode(spec, [spec.query_prefix + str(text)])[0]  # queries only: prefixed
        return QueryEmbedding(pad(l2_normalise(raw)), spec.dims)


_default: EmbeddingRegistry | None = None


def get_registry() -> EmbeddingRegistry:
    global _default
    if _default is None:
        _default = EmbeddingRegistry()
    return _default


def set_encoder_factory(factory: EncoderFactory | None) -> None:
    """Replace the process-wide registry's encoder factory (None restores the real one). Unloads any loaded model."""
    global _default
    if _default is not None:
        _default.unload()
    _default = EmbeddingRegistry(factory) if factory else None


def embed_documents(model_id: str, texts: Sequence[str], registry: EmbeddingRegistry | None = None) -> DocumentEmbeddings:
    return (registry or get_registry()).embed_documents(model_id, texts)


def embed_query(model_id: str, text: str, registry: EmbeddingRegistry | None = None) -> QueryEmbedding:
    return (registry or get_registry()).embed_query(model_id, text)
