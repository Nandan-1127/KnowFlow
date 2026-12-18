"""Extraction tests on tiny files generated here: txt, md, docx (headings), text PDF, blank-page PDF."""

import io

import pytest
from docx import Document
from pypdf import PdfWriter

from app.services.ingestion import extract as ex
from app.services.ingestion.chunking import chunk_document
from app.services.ingestion.extract import SCANNED_PDF_MESSAGE, ExtractionError, extract_text


def make_text_pdf(pages: list[str]) -> bytes:
    """Smallest valid text PDF (Helvetica); written by hand so no PDF-writing package is needed."""
    n = len(pages)
    font_id = 3 + 2 * n
    objs = {1: "<< /Type /Catalog /Pages 2 0 R >>",
            2: "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join(f"{3 + 2 * i} 0 R" for i in range(n)), n),
            font_id: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"}
    for i, text in enumerate(pages):
        pid, cid = 3 + 2 * i, 4 + 2 * i
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objs[pid] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {cid} 0 R "
                     f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>")
        objs[cid] = f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"
    out, offsets = bytearray(b"%PDF-1.4\n"), {}
    for k in sorted(objs):
        offsets[k] = len(out)
        out += f"{k} 0 obj\n{objs[k]}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {font_id + 1}\n0000000000 65535 f \n".encode()
    for k in range(1, font_id + 1):
        out += f"{offsets[k]:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {font_id + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def make_blank_pdf(pages: int = 2) -> bytes:
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def make_docx() -> bytes:
    d = Document()
    d.add_heading("Evaluation Guide", level=1)
    d.add_paragraph("Evaluation measures how well retrieval answers questions.")
    d.add_heading("Metrics", level=2)
    d.add_paragraph("Precision and recall are both used.")
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = "Metric"
    t.rows[0].cells[1].text = "Meaning"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_txt_and_md_are_plain_text():
    r = extract_text("Hello  world.\r\nSecond line.".encode(), "txt")
    assert r.text == "Hello  world.\r\nSecond line." and r.method == "text" and r.page_count == 1 and r.sections == []
    md = "# Title\n\nSome *markdown* text.\n"
    assert extract_text(md.encode(), "md").text == md  # markup kept, as legacy
    assert extract_text(b"\xef\xbb\xbfbom text here", "txt").text == "bom text here"


def test_empty_text_file_errors():
    with pytest.raises(ExtractionError, match="empty"):
        extract_text(b"  \n ", "txt")


def test_docx_text_and_heading_sections():
    r = extract_text(make_docx(), "docx")
    assert [(s.title, s.level) for s in r.sections] == [("Evaluation Guide", 1), ("Metrics", 2)]
    assert "Evaluation Guide\n\nEvaluation measures how well" in r.text
    assert r.text.endswith("Metric\n\nMeaning") and "\n\n\n" not in r.text
    assert r.pages_are_real is False and r.method == "docx"
    chunks = chunk_document(r.text, {"chunking_strategy": "structure", "chunk_size": 800, "chunk_overlap": 0})
    assert {c["section"] for c in chunks} >= {"Evaluation Guide", "Metrics"}


def test_docx_broken_file_errors():
    with pytest.raises(ExtractionError, match="DOCX"):
        extract_text(b"not a zip", "docx")


def test_text_pdf_pages_feed_the_chunker():
    r = extract_text(make_text_pdf(["First page has enough text.", "Second page also has text."]), "pdf")
    assert r.method == "pypdf" and r.page_count == 2 and r.pages_are_real
    assert [p.number for p in r.pages] == [1, 2] and all(p.char_count > 20 for p in r.pages)
    chunks = chunk_document(r.text, {"chunking_strategy": "recursive"})
    assert [c["page"] for c in chunks] == [1, 2]


def test_blank_page_pdf_is_scanned_error():
    with pytest.raises(ExtractionError) as err:
        extract_text(make_blank_pdf(), "pdf")
    assert str(err.value) == "No text layer found (scanned PDF). OCR is not supported yet." == SCANNED_PDF_MESSAGE


def test_pdfplumber_fallback_when_pypdf_finds_nothing(monkeypatch):
    monkeypatch.setattr(ex, "_pypdf_pages", lambda data: ["", ""])
    r = extract_text(make_text_pdf(["Only pdfplumber sees this text.", "Page two text is here."]), "pdf")
    assert r.method == "pdfplumber" and r.page_count == 2 and "Only pdfplumber" in r.text


def test_corrupt_pdf_and_unsupported_type_error():
    with pytest.raises(ExtractionError, match="Could not read this PDF"):
        extract_text(b"%PDF-1.4 garbage", "pdf")
    with pytest.raises(ExtractionError, match="Unsupported"):
        extract_text(b"x", "pptx")
