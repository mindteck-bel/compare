"""Annotated PDF copies — originals untouched; filterable highlights."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from app.compare.diff import compare_documents
from app.compare.models import DiffClass
from app.export.annotate import annotate_copy, annotate_pdf_copy
from app.extractors.registry import extract_file
from app.main import app

FIXTURES = Path(__file__).parent / "fixtures"
client = TestClient(app)


def test_annotate_pdf_marks_both_sides_without_mutating_source():
    left_bytes = (FIXTURES / "left_text.pdf").read_bytes()
    right_bytes = (FIXTURES / "right_text.pdf").read_bytes()
    left_doc = extract_file(FIXTURES / "left_text.pdf")
    right_doc = extract_file(FIXTURES / "right_text.pdf")
    result = compare_documents(left_doc, right_doc)
    assert result.stats.total >= 1

    left_out = annotate_pdf_copy(
        left_bytes, result, "left", filter_mode="all", original_name="left_text.pdf"
    )
    right_out = annotate_pdf_copy(
        right_bytes, result, "right", filter_mode="all", original_name="right_text.pdf"
    )

    assert left_out.supported and right_out.supported
    assert left_out.data[:4] == b"%PDF"
    assert right_out.data[:4] == b"%PDF"
    assert left_out.annotations >= 1
    assert right_out.annotations >= 1
    # Source buffers unchanged
    assert left_bytes == (FIXTURES / "left_text.pdf").read_bytes()
    assert right_bytes == (FIXTURES / "right_text.pdf").read_bytes()
    # Output differs from source (annotations added)
    assert left_out.data != left_bytes
    assert "annotated-left" in left_out.filename
    assert "annotated-right" in right_out.filename

    # Annotated PDF opens and has annotations
    doc = pymupdf.open(stream=left_out.data, filetype="pdf")
    try:
        total_annots = sum(len(list(page.annots() or [])) for page in doc)
        assert total_annots >= 1
    finally:
        doc.close()


def test_substantive_filter_reduces_annotations():
    left_doc = extract_file(FIXTURES / "left_text.pdf")
    right_doc = extract_file(FIXTURES / "right_text.pdf")
    result = compare_documents(left_doc, right_doc)
    left_bytes = (FIXTURES / "left_text.pdf").read_bytes()

    all_out = annotate_pdf_copy(left_bytes, result, "left", filter_mode="all")
    sub_out = annotate_pdf_copy(left_bytes, result, "left", filter_mode="substantive")
    assert all_out.annotations >= sub_out.annotations
    # Substantive-only should still annotate when substantive hunks exist
    if any(h.classification == DiffClass.SUBSTANTIVE for h in result.hunks):
        assert sub_out.annotations >= 1


def test_docx_annotation_stub():
    raw = (FIXTURES / "left.docx").read_bytes()
    left_doc = extract_file(FIXTURES / "left.docx")
    right_doc = extract_file(FIXTURES / "right.docx")
    result = compare_documents(left_doc, right_doc)
    out = annotate_copy(raw, ".docx", result, "left", original_name="left.docx")
    assert out.supported is False
    assert "follow-up" in out.message.lower() or "not implemented" in out.message.lower()


def test_annotated_download_endpoints():
    with (
        (FIXTURES / "left_text.pdf").open("rb") as left,
        (FIXTURES / "right_text.pdf").open("rb") as right,
    ):
        res = client.post(
            "/api/compare",
            files={
                "left": ("left_text.pdf", left, "application/pdf"),
                "right": ("right_text.pdf", right, "application/pdf"),
            },
            data={"text_only": "true"},
        )
    assert res.status_code == 200, res.text
    data = res.json()
    sid = data["session_id"]
    assert data["annotated_copies"]["left_supported"] is True

    left_ann = client.get(f"/api/compare/{sid}/annotated/left?filter=all")
    right_ann = client.get(f"/api/compare/{sid}/annotated/right?filter=substantive")
    assert left_ann.status_code == 200
    assert right_ann.status_code == 200
    assert left_ann.content[:4] == b"%PDF"
    assert right_ann.content[:4] == b"%PDF"
    assert "annotated-left" in left_ann.headers.get("content-disposition", "")
    assert int(left_ann.headers.get("x-compare-annotations", "0")) >= 1

    # DOCX → 501 stub
    with (
        (FIXTURES / "left.docx").open("rb") as left,
        (FIXTURES / "right.docx").open("rb") as right,
    ):
        docx_res = client.post(
            "/api/compare",
            files={
                "left": (
                    "left.docx",
                    left,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
                "right": (
                    "right.docx",
                    right,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            },
        )
    assert docx_res.status_code == 200
    dsid = docx_res.json()["session_id"]
    stub = client.get(f"/api/compare/{dsid}/annotated/left")
    assert stub.status_code == 501


def test_ui_has_annotated_buttons():
    res = client.get("/")
    assert "export-annotated-left" in res.text
    assert "export-annotated-right" in res.text
