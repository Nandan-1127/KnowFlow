"""embedding registry with a FAKE encoder (no ML packages, no database, no downloads).
Every vector below comes from FakeEncoder, so it is FAKE: these tests check plumbing, not embedding quality."""

import gc
import math
import sys
import weakref

import pytest

from app.core.config import Settings
from app.services.rag import embeddings as emb
from app.services.rag.embeddings import (
    INSTALL_HELP,
    REGISTRY,
    STORED_DIMS,
    EmbeddingRegistry,
    MissingMLPackage,
    embed_documents,
    embed_query,
    set_encoder_factory,
)
from app.services.rag.embeddings_hashed import embed_text
from tests.fakes import FakeEncoder

BGE_PREFIX = "Represent this sentence for searching relevant passages: "


def norm(v):
    return math.sqrt(sum(x * x for x in v))


class Factory:
    """Builds FakeEncoders and remembers them (weakly) so tests can count how many are alive."""

    def __init__(self):
        self.made: list[tuple[str, FakeEncoder]] = []
        self.alive = weakref.WeakSet()

    def __call__(self, spec):
        enc = FakeEncoder(spec.dims)
        self.made.append((spec.id, enc))
        self.alive.add(enc)
        return enc


@pytest.fixture
def factory():
    return Factory()


@pytest.fixture
def reg(factory):
    return EmbeddingRegistry(factory, batch_size=4)


def test_registry_entries():
    assert {k: (s.dims, s.family, s.hf_name) for k, s in REGISTRY.items()} == {
        "hashed-128": (128, "hashed", ""),
        "semantic-minilm": (384, "semantic", "sentence-transformers/all-MiniLM-L6-v2"),
        "semantic-bge": (384, "semantic", "BAAI/bge-small-en-v1.5"),
    }
    assert REGISTRY["semantic-bge"].query_prefix == BGE_PREFIX and REGISTRY["semantic-minilm"].query_prefix == ""
    assert STORED_DIMS == 384


def test_prefix_is_applied_to_queries_only(reg, factory):
    reg.embed_documents("semantic-bge", ["alpha", "beta"])
    reg.embed_query("semantic-bge", "what is alpha")
    enc = factory.made[0][1]
    assert enc.calls == [["alpha", "beta"], [BGE_PREFIX + "what is alpha"]]
    # same text as document and as query gives different vectors only because of the prefix
    assert reg.embed_documents("semantic-bge", ["what is alpha"]).vectors[0] != reg.embed_query("semantic-bge", "what is alpha").vector
    reg.embed_query("semantic-minilm", "plain")  # no prefix configured for minilm
    assert factory.made[1][1].calls == [["plain"]]


def test_batching_follows_batch_size_and_keeps_order(reg, factory):
    texts = [f"t{i}" for i in range(10)]
    out = reg.embed_documents("semantic-minilm", texts)
    assert [len(c) for c in factory.made[0][1].calls] == [4, 4, 2]
    assert [t for c in factory.made[0][1].calls for t in c] == texts
    single = [reg.embed_documents("semantic-minilm", [t]).vectors[0] for t in texts]
    assert out.vectors == single  # batching does not change any vector
    assert reg.embed_documents("semantic-minilm", []).vectors == []


def test_batch_size_default_comes_from_settings(monkeypatch):
    monkeypatch.delenv("EMBED_BATCH_SIZE", raising=False)
    assert Settings(_env_file=None).embed_batch_size == 16
    assert Settings(_env_file=None, embed_batch_size=5).embed_batch_size == 5
    with pytest.raises(ValueError):
        Settings(_env_file=None, embed_batch_size=0)
    monkeypatch.setattr(emb, "get_settings", lambda: Settings(_env_file=None, embed_batch_size=3))
    f = Factory()
    EmbeddingRegistry(f).embed_documents("semantic-minilm", ["a"] * 7)
    assert [len(c) for c in f.made[0][1].calls] == [3, 3, 1]


@pytest.mark.parametrize("model", list(REGISTRY))
def test_vectors_are_l2_normalised(reg, model):
    docs = reg.embed_documents(model, ["retrieval augmented generation", "chunking splits documents", "bm25 keyword search"])
    q = reg.embed_query(model, "what is retrieval augmented generation")
    for v in [*docs.vectors, q.vector]:
        assert norm(v) == pytest.approx(1.0, abs=1e-9)


def test_zero_padding_to_384_and_real_dims(reg):
    sem = reg.embed_documents("semantic-minilm", ["x"])
    assert sem.dims == 384 and len(sem.vectors[0]) == 384
    hashed = reg.embed_documents("hashed-128", ["retrieval augmented generation"])
    assert hashed.dims == 128 and len(hashed.vectors[0]) == 384
    assert all(x == 0.0 for x in hashed.vectors[0][128:]) and any(x != 0.0 for x in hashed.vectors[0][:128])
    q = reg.embed_query("hashed-128", "retrieval")
    assert q.dims == 128 and len(q.vector) == 384 and all(x == 0.0 for x in q.vector[128:])


def test_hashed_entry_reuses_the_existing_hashed_function_and_loads_no_encoder(reg, factory):
    text = "retrieval augmented generation finds passages"
    got = reg.embed_documents("hashed-128", [text]).vectors[0][:128]
    # legacy hashed values are rounded to 4 dp; the registry re-normalises to exact unit length (difference ~1e-5)
    assert got == pytest.approx(embed_text(text, "hashed-128"), abs=1e-4)
    assert max(abs(a - b) for a, b in zip(got, embed_text(text, "hashed-128"))) < 5e-5
    assert factory.made == [] and reg.loaded_model is None


def test_only_one_semantic_model_in_memory():
    alive, built, closed = weakref.WeakSet(), [], []

    class Tracked(FakeEncoder):
        def close(self):
            closed.append(self.dims)

    def factory(spec):
        enc = Tracked(spec.dims)
        alive.add(enc)
        built.append(spec.id)  # ids only: no strong reference to the encoder is kept here
        return enc

    reg = EmbeddingRegistry(factory, batch_size=4)
    reg.embed_documents("semantic-minilm", ["a"])
    reg.embed_query("semantic-minilm", "b")
    assert built == ["semantic-minilm"] and reg.loaded_model == "semantic-minilm"  # loaded once, reused (lazy)
    reg.embed_documents("hashed-128", ["c"])
    assert reg.loaded_model == "semantic-minilm" and built == ["semantic-minilm"]  # hashed neither loads nor evicts
    reg.embed_documents("semantic-bge", ["d"])
    gc.collect()
    assert reg.loaded_model == "semantic-bge" and built == ["semantic-minilm", "semantic-bge"]
    assert len(alive) == 1 and closed == [384]  # the first encoder was closed and garbage-collected
    reg.unload()
    gc.collect()
    assert reg.loaded_model is None and len(alive) == 0 and len(closed) == 2


def test_old_model_is_unloaded_before_the_new_one_is_built():
    seen = []

    def factory(spec):
        seen.append((spec.id, len(live)))
        enc = FakeEncoder(spec.dims)
        live.add(enc)
        return enc

    live = weakref.WeakSet()
    reg = EmbeddingRegistry(factory, batch_size=4)
    reg.embed_query("semantic-minilm", "a")
    reg.embed_query("semantic-bge", "a")
    assert seen == [("semantic-minilm", 0), ("semantic-bge", 0)]  # nothing was alive when the second was built


def test_wrong_dimension_from_an_encoder_is_rejected():
    reg = EmbeddingRegistry(lambda spec: FakeEncoder(100), batch_size=4)
    with pytest.raises(ValueError, match="384 dims"):
        reg.embed_documents("semantic-minilm", ["a"])


def test_unknown_model_id():
    with pytest.raises(ValueError, match="Unknown embedding model 'nope'"):
        EmbeddingRegistry(Factory()).embed_query("nope", "x")


def test_missing_package_message_has_the_install_commands(monkeypatch):
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)  # makes `import sentence_transformers` fail
    with pytest.raises(MissingMLPackage) as err:
        EmbeddingRegistry().embed_query("semantic-minilm", "hello")  # real (default) factory
    msg = str(err.value)
    assert "pip install torch --index-url https://download.pytorch.org/whl/cpu" in msg
    assert 'pip install -e ".[ml]"' in msg and msg.index("torch") < msg.index("[ml]")
    assert msg == INSTALL_HELP
    # the hashed model never needs the package
    assert EmbeddingRegistry().embed_query("hashed-128", "hello").dims == 128


def test_module_level_api_uses_the_injected_factory(factory):
    set_encoder_factory(factory)
    try:
        assert embed_documents("semantic-bge", ["a"]).dims == 384
        assert embed_query("semantic-bge", "a").vector != embed_documents("semantic-bge", ["a"]).vectors[0]
        assert len(factory.made) == 1
        assert embed_documents("semantic-minilm", ["a"], registry=EmbeddingRegistry(Factory())).dims == 384
    finally:
        set_encoder_factory(None)


def test_a_model_that_fails_to_load_gives_a_user_message_with_the_install_hint(monkeypatch):
    import types

    def boom(name, device=None):
        raise OSError("no network")

    monkeypatch.setitem(sys.modules, "sentence_transformers", types.SimpleNamespace(SentenceTransformer=boom))  # stub, not the real package
    with pytest.raises(emb.ModelLoadError) as err:
        EmbeddingRegistry().embed_query("semantic-bge", "hello")
    assert not isinstance(err.value, MissingMLPackage)
    msg = str(err.value)
    assert "BAAI/bge-small-en-v1.5" in msg and "OSError" in msg and "HF_HOME" in msg and 'pip install -e ".[ml]"' in msg
