"""REAL models. Skipped unless RUN_MODEL_TESTS=1 (and the `ml` extra plus a download are available).
Not run in the build sandbox: it cannot reach Hugging Face. Run on your machine:
    pip install torch --index-url https://download.pytorch.org/whl/cpu && pip install -e ".[ml]"
    RUN_MODEL_TESTS=1 python -m pytest tests/test_embeddings_models.py -q -s"""

import math

import pytest

from app.services.rag.embeddings import EmbeddingRegistry

pytestmark = pytest.mark.models


def cos(a, b):
    return sum(x * y for x, y in zip(a, b))  # both are unit length


@pytest.mark.parametrize("model", ["semantic-minilm", "semantic-bge"])
def test_real_model_dims_norm_and_meaning(model):
    reg = EmbeddingRegistry()
    try:
        docs = reg.embed_documents(model, ["A cat sits on the mat.", "Stock markets fell sharply today."])
        q = reg.embed_query(model, "Where is the cat?")
        assert docs.dims == 384 and len(docs.vectors[0]) == 384
        assert all(math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, abs_tol=1e-4) for v in [*docs.vectors, q.vector])
        assert cos(q.vector, docs.vectors[0]) > cos(q.vector, docs.vectors[1])
    finally:
        reg.unload()
