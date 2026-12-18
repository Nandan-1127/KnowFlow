"""Chunking: a 1:1 port of the original JavaScript chunker.

Pure functions, no database access. Every length, slice and regex position follows
JavaScript semantics (UTF-16 code units, JS whitespace).
Strategies are heuristic and character-based; token_count is an estimate, not a tokenizer.
"""

from __future__ import annotations

import math
import re
import struct
from typing import NamedTuple, TypedDict

MAX_CHUNKS_PER_DOCUMENT = 300  # legacy lib/api/knowledge.js

# JS \s and String.prototype.trim() whitespace set (differs from Python's str.isspace).
_WS = "\t\n\v\f\r    -     　﻿"
_WS_RE = re.compile(f"[{_WS}]+")
_STRIP = "".join(chr(c) for c in (9, 10, 11, 12, 13, 32, 0xA0, 0x1680, 0x2028, 0x2029, 0x202F, 0x205F, 0x3000, 0xFEFF)) + "".join(
    chr(c) for c in range(0x2000, 0x200B)
)
_ASTRAL = re.compile("[\U00010000-\U0010ffff]")
_LONE = re.compile("[\ud800-\udfff]")
_NOT_EOL = r"[^\n\r  ]"  # JS "." without the s flag

_HEADING_PATTERNS = [
    re.compile(rf"^#{{1,6}}[{_WS}]+({_NOT_EOL}+)\Z", re.ASCII),
    re.compile(
        rf"^(chapter|section|part|unit|module|lecture|topic)[{_WS}]+[\w.]+[{_WS}]*[:.-]?[{_WS}]*({_NOT_EOL}*)\Z",
        re.ASCII | re.IGNORECASE,
    ),
    re.compile(rf"^(\d+(?:\.\d+)*)[.)]?[{_WS}]+({_NOT_EOL}+)\Z", re.ASCII),
    re.compile(r"^([A-Z][A-Za-z0-9 ,&/'()-]{2,60}):\Z", re.ASCII),
]
_END_PUNCT = re.compile(r"[.!?]\Z")
_TITLE_LIKE = re.compile(r"^[A-Z][A-Za-z0-9 ,&/'-]+\Z", re.ASCII)
_SENTENCE_SPLIT = re.compile(rf"(?<=[.!?])[{_WS}]+")


class Chunk(TypedDict):
    text: str
    page: int
    section: str
    chunk_index: int
    char_count: int  # UTF-16 code units of the raw (pre-cleanup) chunk text, as in JS
    token_count: int  # estimate: round(words * 1.3), min 1


class CapResult(NamedTuple):
    chunks: list[Chunk]
    total: int  # chunks produced before the cap
    dropped: int  # chunks cut by the cap (0 if none)


# --- JS emulation helpers -------------------------------------------------------------

def _trim(s: str) -> str:
    return s.strip(_STRIP)


def _to_units(s: str) -> str:
    """One Python char per UTF-16 code unit (astral chars become a surrogate pair)."""
    if not _ASTRAL.search(s):
        return s
    b = s.encode("utf-16-le", "surrogatepass")
    return "".join(map(chr, struct.unpack(f"<{len(b) // 2}H", b)))


def _from_units(s: str) -> str:
    """Rejoin pairs; a lone surrogate (cut through a pair) cannot be stored, so U+FFFD."""
    if not _LONE.search(s):
        return s
    joined = s.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")
    return _LONE.sub("�", joined)


def _js_round(x: float) -> int:
    return math.floor(x + 0.5)


def _num(value: object) -> float:
    """JS Number(value) for the cases config can hold; NaN for anything unparseable."""
    if value is None:
        return 0.0
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return math.nan


def _num_or(value: object, default: float) -> float:
    n = _num(value)
    return default if (math.isnan(n) or n == 0) else n  # JS: Number(x) || default


# --- text.server.js helpers -------------------------------------------------------------

def split_sentences(text: str) -> list[str]:
    collapsed = _WS_RE.sub(" ", text or "")
    return [p for p in (_trim(s) for s in _SENTENCE_SPLIT.split(collapsed)) if p]


def estimate_tokens(text: str) -> int:
    words = len([w for w in _WS_RE.split(_trim(text or "")) if w])
    return max(1, _js_round(words * 1.3))


# --- chunking.server.js -------------------------------------------------------------------

def _detect_heading(line: str) -> str | None:
    trimmed = _trim(line)
    if not trimmed or len(trimmed) > 90:
        return None
    for pattern in _HEADING_PATTERNS:
        m = pattern.match(trimmed)
        if m:
            raw = m.group(2) or m.group(1) if pattern.groups > 1 else m.group(1)
            title = _trim((raw or "").replace("#", "").replace("*", ""))
            if len(title) > 1:
                return title
    if len(trimmed) < 70 and not _END_PUNCT.search(trimmed) and _TITLE_LIKE.match(trimmed):
        return trimmed
    return None


def _windows(text: str, size: int, overlap: int) -> list[str]:
    clean = _trim(text)
    if not clean:
        return []
    if len(clean) <= size:
        return [clean]
    step = max(1, size - overlap)
    out: list[str] = []
    start = 0
    while start < len(clean):
        piece = _trim(clean[start : start + size])
        if len(piece) < 20 and out:
            break
        if piece:
            out.append(piece)
        if start + size >= len(clean):
            break
        start += step
    return out


def _recursive_split(text: str, size: int, overlap: int) -> list[str]:
    paragraphs = [p for p in (_trim(p) for p in re.split(r"\n{2,}", text)) if p]
    pieces: list[str] = []
    for paragraph in paragraphs:
        if len(paragraph) <= size:
            pieces.append(paragraph)
            continue
        buffer = ""
        for sentence in split_sentences(paragraph):
            if not buffer:
                buffer = sentence
            elif len(buffer) + len(sentence) + 1 <= size:
                buffer = f"{buffer} {sentence}"
            else:
                pieces.append(buffer)
                buffer = _trim(f"{buffer[-overlap:]} {sentence}") if overlap > 0 else sentence
        if buffer:
            pieces.append(buffer)

    merged: list[str] = []
    current = ""
    for piece in pieces:
        if not current:
            current = piece
        elif len(current) + len(piece) + 2 <= size:
            current = f"{current}\n\n{piece}"
        else:
            merged.append(current)
            current = _trim(f"{current[-overlap:]}\n\n{piece}") if overlap > 0 else piece
    if current:
        merged.append(current)

    out: list[str] = []
    for piece in merged:
        out.extend(_windows(piece, size, overlap) if len(piece) > size * 1.6 else [piece])
    return out


def _structure_split(text: str, size: int, overlap: int) -> list[tuple[str, str]]:
    sections: list[tuple[str, list[str]]] = []
    title, lines = "", []
    for line in text.split("\n"):
        heading = _detect_heading(line)
        if heading is not None:
            if _trim("".join(lines)):
                sections.append((title, lines))
            title, lines = heading, []
            continue
        lines.append(line)
    if _trim("".join(lines)) or title:
        sections.append((title, lines))

    out: list[tuple[str, str]] = []
    for index, (sec_title, sec_lines) in enumerate(sections):
        body = _trim("\n".join(sec_lines))
        if not body:
            continue
        name = sec_title or f"Section {index + 1}"
        body_limit = max(200, size - len(name) - 4)
        for piece in _recursive_split(body, body_limit, overlap):
            out.append((_trim(f"{name}\n\n{piece}"), name))
    return out


def chunk_document(text: str | None, config: dict | None = None) -> list[Chunk]:
    config = config or {}
    strategy = config.get("chunking_strategy") or "recursive"
    size = max(200, min(4000, _num_or(config.get("chunk_size"), 800)))
    size = int(size)  # fractions truncated
    overlap = int(max(0, min(size // 2, _num_or(config.get("chunk_overlap"), 0))))

    raw = _to_units(str(text or "")).replace("\r\n", "\n")
    chunks: list[tuple[str, int, str]] = []
    for page_index, page_text in enumerate(raw.split("\f")):
        page = page_index + 1
        if not _trim(page_text):
            continue
        if strategy == "fixed":
            chunks.extend((p, page, "") for p in _windows(page_text, size, overlap))
        elif strategy == "structure":
            chunks.extend((p, page, s) for p, s in _structure_split(page_text, size, overlap))
        else:
            chunks.extend((p, page, "") for p in _recursive_split(page_text, size, overlap))

    result: list[Chunk] = []
    for index, (piece, page, section) in enumerate(chunks):
        cleaned = _trim(re.sub(rf"[{_WS}]+\n", "\n", piece))
        if not cleaned:
            continue  # chunk_index is NOT renumbered: gaps are possible, as in JS
        result.append(
            {
                "text": _from_units(cleaned),
                "page": page,
                "section": _from_units(section),
                "chunk_index": index,
                "char_count": len(piece),
                "token_count": estimate_tokens(piece),
            }
        )
    return result


def chunk_stats(chunks: list[Chunk]) -> dict[str, int]:
    if not chunks:
        return {"count": 0, "avg_chars": 0, "avg_tokens": 0, "sections": 0, "pages": 0}
    n = len(chunks)
    return {
        "count": n,
        "avg_chars": _js_round(sum(c["char_count"] for c in chunks) / n),
        "avg_tokens": _js_round(sum(c["token_count"] for c in chunks) / n),
        "sections": len({c["section"] for c in chunks if c["section"]}),
        "pages": len({c["page"] for c in chunks}),
    }


def apply_chunk_cap(chunks: list[Chunk], limit: int = MAX_CHUNKS_PER_DOCUMENT) -> CapResult:
    """Legacy `.slice(0, 300)`, but reporting how many were dropped."""
    kept = chunks[:limit]
    return CapResult(kept, len(chunks), len(chunks) - len(kept))
