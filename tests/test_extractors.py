from pathlib import Path

import pytest

from app.extractors.registry import extract_file

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    "name,fmt",
    [
        ("left.txt", "txt"),
        ("left.docx", "docx"),
        ("left.epub", "epub"),
        ("left_text.pdf", "pdf"),
    ],
)
def test_native_extractors(name, fmt):
    doc = extract_file(FIXTURES / name)
    assert doc.format == fmt
    assert len(doc.text.strip()) > 10
    assert doc.blocks


def test_text_pdf_has_revenue():
    doc = extract_file(FIXTURES / "left_text.pdf")
    assert "Revenue" in doc.text or "100" in doc.text


def test_docx_paragraphs():
    doc = extract_file(FIXTURES / "left.docx")
    assert "100 dollars" in doc.text
    assert doc.meta.get("paragraphs", 0) >= 1


def test_epub_chapters():
    doc = extract_file(FIXTURES / "left.epub")
    assert "100" in doc.text
    assert doc.meta.get("chapters", 0) >= 1


def test_scanned_pdf_ocr():
    doc = extract_file(FIXTURES / "left_scanned.pdf")
    # OCR may misread some glyphs; require roughly correct content.
    compact = doc.text.lower().replace(" ", "")
    assert "contract" in compact or "party" in compact or "100" in compact
    assert doc.meta.get("ocr_pages") or "OCR" in " ".join(doc.warnings)


def test_image_ocr():
    doc = extract_file(FIXTURES / "ocr_sample.png")
    compact = doc.text.lower().replace(" ", "")
    assert "building" in compact or "receipt" in compact or "o1" in compact or "01" in compact
