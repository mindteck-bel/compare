"""PDF report of mistakes / misspellings grouped by page or section."""

from __future__ import annotations

import io
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Iterable

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.compare.models import CompareResult, DiffClass, DiffHunk, DiffKind

_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'\-]*")

CLASS_LABELS = {
    DiffClass.SUBSTANTIVE: "Substantive",
    DiffClass.OCR_LIKELY: "OCR-likely",
    DiffClass.PUNCTUATION: "Punctuation",
    DiffClass.WHITESPACE: "Whitespace",
}

CLASS_COLORS = {
    DiffClass.SUBSTANTIVE: colors.HexColor("#ffe8e2"),
    DiffClass.OCR_LIKELY: colors.HexColor("#fff4d6"),
    DiffClass.PUNCTUATION: colors.HexColor("#eef2ee"),
    DiffClass.WHITESPACE: colors.HexColor("#eef2ee"),
}


def section_key_for_hunk(hunk: DiffHunk) -> str:
    """
    Group key: page for PDFs, chapter/paragraph for DOCX/EPUB, image, or Document.
    Prefer left anchor, then right.
    """
    for anchor in (hunk.left_anchor, hunk.right_anchor):
        if anchor is None:
            continue
        label = (anchor.label or "").strip()
        if label:
            return label
        if anchor.kind == "page" and anchor.index:
            return f"Page {anchor.index}"
        if anchor.kind == "chapter" and anchor.index:
            return f"Chapter {anchor.index}"
        if anchor.kind == "paragraph" and anchor.index:
            return f"Paragraph {anchor.index}"
        if anchor.kind == "image":
            return "Image"
    return "Document"


def group_hunks_by_section(hunks: Iterable[DiffHunk]) -> list[tuple[str, list[DiffHunk]]]:
    """Preserve first-seen section order; keep hunk order within each section."""
    buckets: dict[str, list[DiffHunk]] = defaultdict(list)
    order: list[str] = []
    for hunk in hunks:
        key = section_key_for_hunk(hunk)
        if key not in buckets:
            order.append(key)
        buckets[key].append(hunk)
    return [(key, buckets[key]) for key in order]


def misspelling_pairs(hunk: DiffHunk) -> list[tuple[str, str]]:
    """
    Optional word-pair view for replace hunks (left word → right word).
    Useful as a misspelling-style summary when both sides are short tokens.
    """
    if hunk.kind != DiffKind.REPLACE:
        return []
    left = (hunk.left or "").strip()
    right = (hunk.right or "").strip()
    if not left or not right:
        return []

    # Single-token / short phrase pair
    if len(left) <= 48 and len(right) <= 48 and "\n" not in left and "\n" not in right:
        lw = _WORD_RE.findall(left)
        rw = _WORD_RE.findall(right)
        if len(lw) == 1 and len(rw) == 1 and lw[0].lower() != rw[0].lower():
            return [(lw[0], rw[0])]
        if left != right:
            return [(left, right)]

    # Align words when counts match and some differ
    lw = _WORD_RE.findall(left)
    rw = _WORD_RE.findall(right)
    if lw and rw and len(lw) == len(rw):
        pairs = [(a, b) for a, b in zip(lw, rw) if a != b]
        if pairs and len(pairs) <= 8:
            return pairs
    return []


def _esc(text: str) -> str:
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _snippet(text: str, limit: int = 160) -> str:
    t = " ".join((text or "").split())
    if len(t) > limit:
        return t[: limit - 1] + "…"
    return t


def build_mistakes_pdf(result: CompareResult) -> bytes:
    """Render a page/section-grouped PDF of all differences."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Mistakes report — {result.left.filename} vs {result.right.filename}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "MistakesTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=16,
        spaceAfter=6,
        textColor=colors.HexColor("#1a1f1c"),
    )
    subtitle_style = ParagraphStyle(
        "MistakesSub",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#3d453f"),
        spaceAfter=4,
    )
    section_style = ParagraphStyle(
        "SectionHead",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        spaceBefore=12,
        spaceAfter=6,
        textColor=colors.HexColor("#1a1f1c"),
    )
    cell_style = ParagraphStyle(
        "Cell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=10,
        alignment=TA_LEFT,
    )
    note_style = ParagraphStyle(
        "Note",
        parent=styles["Normal"],
        fontSize=8,
        textColor=colors.HexColor("#5a635c"),
        spaceBefore=4,
        spaceAfter=8,
    )

    story: list = []
    stats = result.stats
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    story.append(Paragraph("Mistakes &amp; misspellings report", title_style))
    story.append(
        Paragraph(
            f"<b>{_esc(result.left.filename)}</b> ↔ <b>{_esc(result.right.filename)}</b>",
            subtitle_style,
        )
    )
    story.append(
        Paragraph(
            f"Generated {generated} · Total {stats.total} · "
            f"Substantive {stats.substantive} · OCR-likely {stats.ocr_likely} · "
            f"Punctuation {stats.punctuation} · Whitespace {stats.whitespace} · "
            f"Similarity {stats.similarity:.1%}",
            subtitle_style,
        )
    )
    story.append(
        Paragraph(
            "Differences are grouped by page (PDF) or chapter/section (DOCX/EPUB). "
            "OCR-likely rows are probable artifacts — not silently ignored. "
            "Tiny real typos stay substantive.",
            note_style,
        )
    )

    grouped = group_hunks_by_section(result.hunks)
    if not grouped:
        story.append(Paragraph("No differences found.", cell_style))
        doc.build(story)
        return buffer.getvalue()

    for section, hunks in grouped:
        story.append(
            Paragraph(
                f"{_esc(section)} <font size='8' color='#5a635c'>({len(hunks)})</font>",
                section_style,
            )
        )
        header = [
            Paragraph("<b>#</b>", cell_style),
            Paragraph("<b>Class</b>", cell_style),
            Paragraph("<b>Kind</b>", cell_style),
            Paragraph("<b>Left</b>", cell_style),
            Paragraph("<b>Right</b>", cell_style),
            Paragraph("<b>Word pairs</b>", cell_style),
            Paragraph("<b>Reasons</b>", cell_style),
        ]
        rows: list[list] = [header]
        row_colors: list[colors.Color] = [colors.HexColor("#e7e1d4")]

        for i, hunk in enumerate(hunks, 1):
            pairs = misspelling_pairs(hunk)
            pair_txt = ", ".join(f"{a} → {b}" for a, b in pairs) if pairs else "—"
            left_txt = _snippet(hunk.left) if hunk.left else "—"
            right_txt = _snippet(hunk.right) if hunk.right else "—"
            reasons = ", ".join(hunk.reasons) if hunk.reasons else "—"
            cls_label = CLASS_LABELS.get(hunk.classification, hunk.classification.value)
            rows.append(
                [
                    Paragraph(str(i), cell_style),
                    Paragraph(_esc(cls_label), cell_style),
                    Paragraph(_esc(hunk.kind.value), cell_style),
                    Paragraph(f"<font face='Courier'>{_esc(left_txt)}</font>", cell_style),
                    Paragraph(f"<font face='Courier'>{_esc(right_txt)}</font>", cell_style),
                    Paragraph(_esc(pair_txt), cell_style),
                    Paragraph(_esc(reasons), cell_style),
                ]
            )
            row_colors.append(CLASS_COLORS.get(hunk.classification, colors.white))

        table = Table(
            rows,
            colWidths=[12 * mm, 22 * mm, 16 * mm, 35 * mm, 35 * mm, 28 * mm, 30 * mm],
            repeatRows=1,
        )
        style_cmds = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7e1d4")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d4cfc2")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]
        for r_idx, bg in enumerate(row_colors):
            if r_idx == 0:
                continue
            style_cmds.append(("BACKGROUND", (0, r_idx), (-1, r_idx), bg))
        table.setStyle(TableStyle(style_cmds))
        story.append(table)
        story.append(Spacer(1, 4 * mm))

    doc.build(story)
    return buffer.getvalue()
