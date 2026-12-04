"""Text-only / skip-images compare mode."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.extractors.image import ImageExtractor
from app.extractors.pdf import PdfExtractor
from app.extractors.registry import extract_file
from app.main import app

FIXTURES = Path(__file__).parent / "fixtures"
client = TestClient(app)


def test_image_extractor_skips_in_text_only():
    doc = ImageExtractor().extract(FIXTURES / "ocr_sample.png", text_only=True)
    assert doc.text == ""
    assert doc.meta.get("skipped") is True
    assert any("Text-only" in w for w in doc.warnings)


def test_pdf_text_only_skips_ocr(monkeypatch):
    calls = {"ocr": 0}

    def boom(*_a, **_k):
        calls["ocr"] += 1
        raise AssertionError("OCR should not run in text-only mode")

    monkeypatch.setattr("app.extractors.pdf.convert_from_path", boom)
    monkeypatch.setattr("app.extractors.pdf.ocr_image", boom)

    doc = PdfExtractor().extract(FIXTURES / "left_scanned.pdf", text_only=True)
    assert calls["ocr"] == 0
    assert doc.meta.get("text_only") is True
    assert doc.meta.get("skipped_image_pages")
    assert any("Text-only" in w or "skipped" in w.lower() for w in doc.warnings)


def test_pdf_with_ocr_still_runs_when_not_text_only():
    # Native text PDF should not need OCR; just ensure extract_file works
    doc = extract_file(FIXTURES / "left_text.pdf", text_only=False)
    assert "Revenue" in doc.text or "100" in doc.text
    assert doc.meta.get("text_only") is False


def test_compare_api_text_only_flag_on_scanned_pdf():
    with (
        (FIXTURES / "left_scanned.pdf").open("rb") as left,
        (FIXTURES / "right_scanned.pdf").open("rb") as right,
        patch("app.extractors.pdf.convert_from_path") as convert,
        patch("app.extractors.pdf.ocr_image") as ocr,
    ):
        convert.side_effect = AssertionError("should not OCR")
        ocr.side_effect = AssertionError("should not OCR")
        res = client.post(
            "/api/compare",
            files={
                "left": ("left_scanned.pdf", left, "application/pdf"),
                "right": ("right_scanned.pdf", right, "application/pdf"),
            },
            data={"text_only": "true"},
        )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["text_only"] is True
    assert data["left"]["meta"].get("text_only") is True
    assert data["left"]["meta"].get("skipped_image_pages") or any(
        "Text-only" in w for w in data["left"]["warnings"]
    )


def test_ui_mentions_text_only_and_mistakes_pdf():
    res = client.get("/")
    assert res.status_code == 200
    assert "text-only" in res.text
    assert "export-mistakes-pdf" in res.text
