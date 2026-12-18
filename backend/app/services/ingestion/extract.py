"""Text extraction for txt, md, docx and pdf. Pure functions on bytes: no DB, no network, no OCR.

Output shape: `Extraction.text` is what `chunking.chunk_document(text, config)` takes. PDF pages are
joined with a form feed ("\\f"), which is how the chunker assigns `page`.
"""

from __future__ import annotations

import io
import re
from typing import NamedTuple

SCANNED_PDF_MESSAGE = "No text layer found (scanned PDF). OCR is not supported yet."
MIN_PDF_CHARS = 20  # legacy: a PDF with fewer than 20 characters of text was an error


class ExtractionError(ValueError):
    """A user-presentable reason why text could not be extracted."""


class PageInfo(NamedTuple):
    number: int  # 1-based
    char_count: int  # characters of text found on this page (0 = nothing readable)


class SectionInfo(NamedTuple):
    title: str
    level: int  # 1 for Title/Heading 1, ...


class Extraction(NamedTuple):
    text: str
    pages: list[PageInfo]
    sections: list[SectionInfo]  # docx heading styles only; empty for txt, md, pdf
    page_count: int
    pages_are_real: bool  # True for PDF (one entry per PDF page); False = estimate or text-only
    method: str  # "text", "docx", "pypdf" or "pdfplumber"


# --- txt / md --------------------------------------------------------------------------------

def _extract_plain(data: bytes) -> Extraction:
    text = data.decode("utf-8-sig", errors="replace")
    if not text.strip():
        raise ExtractionError("This file is empty")
    parts = text.split("\f")  # keep legacy text untouched; a form feed in the file is a page break
    pages = [PageInfo(i + 1, len(p.strip())) for i, p in enumerate(parts)]
    return Extraction(text, pages, [], len(parts), len(parts) > 1, "text")


# --- docx ------------------------------------------------------------------------------------

def _extract_docx(data: bytes) -> Extraction:
    from docx import Document
    from docx.oxml.ns import qn
    from lxml import etree

    try:
        body = Document(io.BytesIO(data)).element.body
    except Exception as exc:  # bad zip, missing document.xml, ...
        raise ExtractionError("This DOCX file has no readable document body") from exc

    w_t, w_tab, w_br, w_p, w_tr, w_r = (qn(f"w:{n}") for n in ("t", "tab", "br", "p", "tr", "r"))
    out: list[str] = []
    sections: list[SectionInfo] = []
    # Mirrors legacy docxXmlToText: tab -> \t, br -> \n, paragraph end -> blank line, row end -> \n.
    for el in etree.iterwalk(body, events=("end",)):
        el = el[1]
        tag = el.tag
        if tag == w_t:
            out.append(el.text or "")
        elif tag == w_tab and el.getparent().tag == w_r:
            out.append("\t")
        elif tag == w_br:
            out.append("\n")
        elif tag == w_p:
            out.append("\n\n")
            ppr = el.find(qn("w:pPr"))
            style = ppr.find(qn("w:pStyle")) if ppr is not None else None
            style_id = (style.get(qn("w:val")) if style is not None else "") or ""
            m = re.fullmatch(r"(?i)heading\s*(\d)|title", style_id)
            if m:
                title = "".join(t.text or "" for t in el.iter(w_t)).strip()
                if title:
                    sections.append(SectionInfo(title, int(m.group(1)) if m.group(1) else 1))
        elif tag == w_tr:
            out.append("\n")

    text = "".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text).strip()
    if not text:
        raise ExtractionError("This DOCX file has no readable text")
    count = max(1, round(len(text) / 3000))  # legacy estimate; DOCX has no reliable page numbers
    return Extraction(text, [PageInfo(1, len(text))], sections, count, False, "docx")


# --- pdf -------------------------------------------------------------------------------------

def _pypdf_pages(data: bytes) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise ExtractionError("This PDF is password-protected")
    return [(page.extract_text() or "") for page in reader.pages]


def _pdfplumber_pages(data: bytes) -> list[str]:
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return [(page.extract_text() or "") for page in pdf.pages]


def _usable(pages: list[str]) -> bool:
    return sum(len(p.strip()) for p in pages) >= MIN_PDF_CHARS


def _extract_pdf(data: bytes) -> Extraction:
    method = "pypdf"
    try:
        pages = _pypdf_pages(data)
    except ExtractionError:
        raise
    except Exception:
        pages = []
    if not _usable(pages):
        method = "pdfplumber"
        try:
            pages = _pdfplumber_pages(data)
        except ExtractionError:
            raise
        except Exception as exc:
            if not pages:
                raise ExtractionError("Could not read this PDF") from exc
    if not _usable(pages):
        raise ExtractionError(SCANNED_PDF_MESSAGE)
    infos = [PageInfo(i + 1, len(p.strip())) for i, p in enumerate(pages)]
    text = "\f".join(p.replace("\f", " ") for p in pages)  # blank pages stay, so numbers line up
    return Extraction(text, infos, [], len(pages), True, method)


# --- entry point -----------------------------------------------------------------------------

def extract_text(data: bytes, file_type: str) -> Extraction:
    kind = (file_type or "").lower().lstrip(".")
    if kind in ("txt", "md"):
        return _extract_plain(data)
    if kind == "docx":
        return _extract_docx(data)
    if kind == "pdf":
        return _extract_pdf(data)
    raise ExtractionError(f"Unsupported file type: {file_type!r}")
