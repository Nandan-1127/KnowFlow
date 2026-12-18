"""Hashed / "semantic-style" feature-hashing vectors: a 1:1 port of the original JavaScript embedding module
(and the text helpers it uses). Pure functions, no database.

These are NOT neural embeddings. Model ids are not renamed here; this module only provides the hashing
function. The JS 4000-entry cache is skipped. Parity with the JS reference is pinned by the golden fixtures in fixtures/golden.
"""

from __future__ import annotations

import math
import re

_WS = "\t\n\v\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"  # JS \s
_WS_RE = re.compile(f"[{_WS}]+")
_NON_WORD = re.compile(f"[^a-z0-9{_WS}'-]")

STOPWORDS = frozenset('a an and are as at be been being by for from had has have how i if in into is it its of on or our that the their them then there these they this those to was were what when where which who why will with you your does do can could should would about than so but not no we us also may might must before after up down out over again just very more most such only own same too now one give given'.split(" "))

CONCEPT_GROUPS = [
    ('cost', 'price', 'pricing', 'expensive', 'cheap', 'budget', 'fee', 'spend',),
    ('fast', 'quick', 'latency', 'speed', 'slow', 'delay', 'throughput', 'performance',),
    ('retrieve', 'retrieval', 'search', 'lookup', 'fetch', 'query', 'find',),
    ('chunk', 'chunking', 'split', 'segment', 'window', 'passage', 'slice',),
    ('embedding', 'vector', 'embed', 'representation', 'encode',),
    ('error', 'failure', 'bug', 'issue', 'problem', 'exception', 'break',),
    ('method', 'approach', 'technique', 'strategy', 'algorithm', 'way',),
    ('document', 'doc', 'file', 'paper', 'note', 'notes', 'reading', 'material',),
    ('explain', 'describe', 'definition', 'define', 'meaning', 'mean',),
    ('improve', 'increase', 'boost', 'better', 'optimize', 'higher',),
    ('reduce', 'decrease', 'lower', 'cut', 'smaller',),
    ('evaluate', 'evaluation', 'measure', 'metric', 'score', 'benchmark', 'test',),
    ('compare', 'comparison', 'difference', 'versus', 'vs', 'contrast',),
    ('train', 'training', 'learn', 'learning', 'model', 'fit',),
    ('network', 'neural', 'layer', 'layers', 'architecture', 'perceptron',),
    ('data', 'dataset', 'corpus', 'records', 'sample',),
    ('memory', 'storage', 'size', 'capacity', 'space',),
    ('rank', 'ranking', 'rerank', 'reorder', 'order', 'position',),
    ('graph', 'node', 'edge', 'tree', 'path',),
    ('probable', 'probability', 'likely', 'chance', 'distribution',),
    ('matrix', 'tensor', 'dimension', 'dimensions', 'axis',),
    ('function', 'method', 'procedure', 'routine', 'call',),
    ('complexity', 'bigo', 'asymptotic', 'order', 'growth',),
    ('compile', 'compiler', 'parse', 'parser', 'syntax', 'grammar',),
    ('energy', 'force', 'power', 'work', 'momentum',),
    ('cell', 'membrane', 'organism', 'protein', 'dna',),
]
CONCEPT_LOOKUP: dict[str, int] = {}
for _index, _group in enumerate(CONCEPT_GROUPS):
    for _word in _group:
        CONCEPT_LOOKUP[_word] = _index  # later group wins, as Map.set does

# model id -> (dims, family). Ids are the existing ones (see legacy ragConfig EMBEDDING_OPTIONS).
MODELS = {"semantic-bge": (384, "semantic"), "semantic-minilm": (256, "semantic"), "hashed-128": (128, "hashed")}
DEFAULT_MODEL = "semantic-minilm"
_DEFAULT_SPEC = (256, "semantic")  # JS: dimsFor -> 256, familyFor -> "semantic" for an unknown id


def model_spec(model_id: str) -> tuple[int, str]:
    return MODELS.get(model_id, _DEFAULT_SPEC)


def embedding_dims(model_id: str) -> int:
    return model_spec(model_id)[0]


def normalize(text: object) -> str:
    s = str(text or "").lower().replace("\u2018", "'").replace("\u2019", "'")
    return _WS_RE.sub(" ", _NON_WORD.sub(" ", s)).strip(" ")


def stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 6 and w.endswith("ingly"):
        return w[:-5]
    if len(w) > 5 and w.endswith("ing"):
        return w[:-3]
    if len(w) > 5 and w.endswith("edly"):
        return w[:-4]
    if len(w) > 4 and w.endswith("ed"):
        return w[:-2]
    if len(w) > 4 and w.endswith("es"):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def tokenize(text: object, keep_stopwords: bool = False) -> list[str]:
    stemmed = (stem(t) for t in normalize(text).split(" ") if t)
    return [t for t in stemmed if len(t) > 1 and (keep_stopwords or t not in STOPWORDS)]


def term_frequency(text: object) -> dict[str, int]:
    tf: dict[str, int] = {}
    for token in tokenize(text):
        tf[token] = tf.get(token, 0) + 1
    return tf  # insertion order = first-seen order, like a JS Map


def char_trigrams(token: str) -> list[str]:
    if len(token) < 4:
        return [token]
    return [token[i : i + 3] for i in range(len(token) - 2)]


def fnv1a(s: str) -> int:
    """32-bit FNV-1a over UTF-16 units. Callers only pass ASCII, where units equal code points."""
    h = 0x811C9DC5
    for ch in s:
        h ^= ord(ch)
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def _js_round(x: float) -> float:
    return float(math.floor(x + 0.5))


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = 0.0
    for v in vec:
        norm += v * v
    norm = math.sqrt(norm) or 1.0
    return [_js_round((v / norm) * 10000) / 10000 for v in vec]


def embed_text(text: object, model_id: str = DEFAULT_MODEL) -> list[float]:
    dims, family = model_spec(model_id)
    vec = [0.0] * dims
    tf = term_frequency(text)
    tokens = list(tf)

    def add(index: int, weight: float) -> None:
        vec[index % dims] += weight

    for token in tokens:
        tf_weight = 1 + math.log(tf[token])
        base = fnv1a(token)
        add(base, tf_weight * (1 if base % 2 == 0 else -1))
        if family == "semantic":
            for gram in char_trigrams(token):
                h = fnv1a(f"g:{gram}")
                add(h, 0.45 * (tf_weight / math.sqrt(len(gram))) * (1 if h % 2 == 0 else -1))
            concept = CONCEPT_LOOKUP.get(token)
            if concept is not None:
                add(fnv1a(f"c:{concept}"), 1.1 * tf_weight)
            add(fnv1a(f"p:{token[:4]}"), 0.35 * tf_weight)

    if family == "semantic":
        for i in range(len(tokens) - 1):
            h = fnv1a(f"b:{tokens[i]}|{tokens[i + 1]}")
            add(h, 0.3 * (1 if h % 2 == 0 else -1))

    return _l2_normalize(vec)


def cosine(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = na = nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if not na or not nb:
        return 0.0
    return dot / (math.sqrt(na) * math.sqrt(nb))
