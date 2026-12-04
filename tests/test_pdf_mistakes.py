"""Tests for page/section-grouped mistakes PDF report."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.compare.models import (
    Anchor,
    CompareResult,
    DiffClass,
    DiffHunk,
    DiffKind,
    DiffStats,
    ExtractedDocument,
)
from app.export.pdf_mistakes import (
    build_mistakes_pdf,
    group_hunks_by_section,
    misspelling_pairs,
    section_key_for_hunk,
)
from app.main import app

FIXTURES = Path(__file__).parent / "fixtures"
client = TestClient(app)


def _hunk(
    hid: str,
    left: str,
    right: str,
    *,
    page: int | None = None,
    chapter: int | None = None,
    classification: DiffClass = DiffClass.SUBSTANTIVE,
) -> DiffHunk:
    if page is not None:
        anchor = Anchor(kind="page", index=page, label=f"Page {page}", offset=0)
    elif chapter is not None:
        anchor = Anchor(
            kind="chapter",
            index=chapter,
            label=f"Chapter {chapter}: intro",
            offset=0,
        )
    else:
        anchor = Anchor(kind="paragraph", index=1, label="Document", offset=0)
    return DiffHunk(
        id=hid,
        kind=DiffKind.REPLACE,
        classification=classification,
        reasons=["test"],
        left=left,
        right=right,
        left_anchor=anchor,
        right_anchor=anchor,
    )


def test_section_key_prefers_page_label():
    h = _hunk("h1", "a", "b", page=3)
    assert section_key_for_hunk(h) == "Page 3"


def test_group_hunks_by_page_preserves_order():
    hunks = [
        _hunk("h1", "one", "won", page=2),
        _hunk("h2", "two", "too", page=1),
        _hunk("h3", "three", "tree", page=2),
        _hunk("h4", "ch", "chapter", chapter=1),
    ]
    grouped = group_hunks_by_section(hunks)
    assert [k for k, _ in grouped] == ["Page 2", "Page 1", "Chapter 1: intro"]
    assert [h.id for h in grouped[0][1]] == ["h1", "h3"]
    assert [h.id for h in grouped[1][1]] == ["h2"]


def test_misspelling_pairs_single_token():
    h = _hunk("h1", "colour", "color")
    assert misspelling_pairs(h) == [("colour", "color")]


def test_build_mistakes_pdf_bytes_and_grouping():
    left = ExtractedDocument(filename="left.pdf", format="pdf", text="one two")
    right = ExtractedDocument(filename="right.pdf", format="pdf", text="won too")
    hunks = [
        _hunk("h1", "one", "won", page=1),
        _hunk("h2", "two", "too", page=2, classification=DiffClass.OCR_LIKELY),
    ]
    result = CompareResult(
        left=left,
        right=right,
        hunks=hunks,
        stats=DiffStats(total=2, substantive=1, ocr_likely=1, similarity=0.5),
    )
    pdf = build_mistakes_pdf(result)
    assert pdf[:4] == b"%PDF"
    assert len(pdf) > 500
    # Ensure grouping helpers used for both pages
    keys = [k for k, _ in group_hunks_by_section(hunks)]
    assert keys == ["Page 1", "Page 2"]


def test_export_mistakes_pdf_endpoint():
    with (FIXTURES / "left.txt").open("rb") as left, (FIXTURES / "right.txt").open(
        "rb"
    ) as right:
        res = client.post(
            "/api/compare",
            files={
                "left": ("left.txt", left, "text/plain"),
                "right": ("right.txt", right, "text/plain"),
            },
            data={"text_only": "false"},
        )
    assert res.status_code == 200, res.text
    sid = res.json()["session_id"]
    pdf = client.get(f"/api/compare/{sid}/export.mistakes.pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content[:4] == b"%PDF"
    assert "mistakes-" in pdf.headers.get("content-disposition", "")
