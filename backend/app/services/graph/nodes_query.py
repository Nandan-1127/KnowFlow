"""1:1 port of classifyQuery, decomposeQuery and rewriteFollowUp (legacy graph.server.js). Pure functions.
HEURISTIC: regex rules and word counts, no model.

JS regex behaviour is reproduced on purpose: re.ASCII keeps \\b and ignore-case ASCII-only (as in JS without the
u flag); JS \\s and trim() cover a different whitespace set from Python's, so that set is spelled out; JS `$` is
Python \\Z."""

import re
from collections.abc import Mapping, Sequence
from typing import Any

from app.services.graph.state import Classification
from app.services.rag.text import tokenize

# ECMAScript WhiteSpace + LineTerminator
JS_WS = "\t\n\v\f\r \xa0\u1680" + "".join(map(chr, range(0x2000, 0x200B))) + "\u2028\u2029\u202f\u205f\u3000\ufeff"
_S = f"[{re.escape(JS_WS)}]"
_A = re.ASCII
_AI = re.ASCII | re.IGNORECASE

FOLLOW_UP_PATTERN = re.compile(
    r"^(and|also|so|then|but|why|how about|what about|does it|do they|is it|are they|can you|explain that|more|"
    r"tell me more|elaborate|compare that|what else|which one|there)\b", _AI)
GREETING_PATTERN = re.compile(
    r"^(hi|hello|hey|thanks|thank you|ok|okay|great|cool|nice|got it|bye|good morning|good evening)\b", _AI)
_COMPARE = re.compile(
    r"\b(compare|contrast|versus|vs\.?|difference|differences|better than|trade-?off|which is better|which one)\b", _A)
_PROCEDURE = re.compile(r"^(how (do|does|can|should|would|to)|what are the steps|walk me through|explain how to)", _A)
_CONJUNCTION = re.compile(r"\b(and|also|then|while|whereas)\b", _A)
_AND_WHY_HOW = re.compile(r"\b(and|then)\b[^.]*\b(why|how)\b", _A)
_DEFINITION = re.compile(r"^(what is|what are|define|meaning of|what does)\b", _A)
_LEADING_COMPARE = re.compile(rf"^(compare|contrast){_S}+", _AI)
_TRAILING_QUESTION = re.compile(r"\?+\Z")
_VERSUS = re.compile(rf"{_S}+(?:vs\.?|versus){_S}+", _AI)
_AND = re.compile(rf"{_S}+and{_S}+", _AI)
_SEPARATOR = re.compile(rf"{_S}*;{_S}*|{_S}*\?{_S}+")
_SPACES = re.compile(f"{_S}+")
_TRAILING_PUNCT = re.compile(r"[?.!]+\Z")


def _text(value: object) -> str:
    return str(value or "")


def classify_query(query: object) -> Classification:
    raw = _text(query).strip(JS_WS)
    lower = raw.lower()
    words = len(tokenize(raw))
    has_compare = bool(_COMPARE.search(lower))
    has_procedure = bool(_PROCEDURE.search(lower))
    multi_signal = (
        raw.count("?") > 1
        or (len(_CONJUNCTION.findall(lower)) >= 2 and words > 10)
        or bool(_AND_WHY_HOW.search(lower))
    )
    conversational = bool(GREETING_PATTERN.search(lower)) and words <= 5

    intent = "factual"
    if conversational:
        intent = "conversational"
    elif has_compare:
        intent = "comparative"
    elif multi_signal:
        intent = "multi_hop"
    elif has_procedure:
        intent = "procedural"
    elif _DEFINITION.search(lower):
        intent = "definition"

    high = intent in ("comparative", "multi_hop")
    complexity = "none" if intent == "conversational" else "high" if high else "medium" if words > 18 else "low"
    route = "direct" if conversational else "decompose" if high else "single"
    signals = [
        name for name, on in (
            ("comparison cue", has_compare), ("multiple questions", multi_signal),
            ("procedure cue", has_procedure), ("small talk", conversational),
        ) if on
    ]
    return {"intent": intent, "complexity": complexity, "route": route, "tokens": words, "signals": signals}


def decompose_query(query: object) -> list[str]:
    cleaned = _TRAILING_QUESTION.sub("", _LEADING_COMPARE.sub("", _text(query), count=1)).strip(JS_WS)
    parts = _VERSUS.split(cleaned)
    if len(parts) == 1:
        parts = _AND.split(cleaned)
    if len(parts) == 1:
        parts = _SEPARATOR.split(cleaned)
    trimmed = (part.strip(JS_WS) for part in parts)
    unique = list(dict.fromkeys(p for p in trimmed if len([w for w in _SPACES.split(p) if w]) >= 2))
    return unique[:4] if len(unique) > 1 else []


def rewrite_follow_up(query: object, history: Sequence[Mapping[str, Any]] = ()) -> str | None:
    last_user = next((m for m in reversed(history) if m.get("role") == "user"), None)
    if last_user is None:
        return None
    trimmed = _text(query).strip(JS_WS)
    if not (FOLLOW_UP_PATTERN.search(trimmed) or len(tokenize(trimmed)) <= 3):
        return None
    base = _SPACES.sub(" ", _text(last_user.get("content"))).strip(JS_WS)
    if not base:
        return None
    merged = f"{_TRAILING_PUNCT.sub('', base)} — {trimmed}"
    return None if len(merged.encode("utf-16-le", "surrogatepass")) // 2 > 400 else merged  # JS .length
