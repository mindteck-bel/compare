"""Annotate document *copies* with diff highlights (originals never modified)."""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass
from typing import Literal

from app.compare.diff import filter_hunks
from app.compare.models import CompareResult, DiffClass, DiffHunk, DiffKind

logger = logging.getLogger(__name__)

Side = Literal["left", "right"]

# Highlight colors (RGB 0–1)
_COLOR_DELETE = (0.92, 0.45, 0.38)  # left removals / old side of replace
_COLOR_INSERT = (0.35, 0.72, 0.55)  # right insertions / new side of replace
_COLOR_CHANGE = (0.95, 0.75, 0.25)  # replace when classifying OCR-ish
_COLOR_NOTE = (0.55, 0.65, 0.85)


@dataclass
class AnnotateOutcome:
    data: bytes
    filename: str
    format: str
    annotations: int
    fallback_notes: int
    supported: bool
    message: str = ""


def _search_needles(text: str) -> list[str]:
    """Build search needles from a hunk snippet (prefer shorter unique tokens)."""
    raw = " ".join((text or "").split()).strip()
    if not raw:
        return []
    needles = [raw]
    if len(raw) > 80:
        needles.append(raw[:80].rstrip())
    # Word-ish tokens for fuzzy fallback
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-]{2,}", raw)
    if 1 <= len(words) <= 6:
        joined = " ".join(words)
        if joined not in needles:
            needles.append(joined)
    elif len(words) > 6:
        chunk = " ".join(words[:5])
        if chunk not in needles:
            needles.append(chunk)
    # Deduplicate preserving order
    seen: set[str] = set()
    out: list[str] = []
    for n in needles:
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def _page_index(hunk: DiffHunk, side: Side) -> int | None:
    anchor = hunk.left_anchor if side == "left" else hunk.right_anchor
    if anchor is None:
        anchor = hunk.left_anchor or hunk.right_anchor
    if anchor is None:
        return None
    if anchor.kind == "page" and anchor.index > 0:
        return anchor.index - 1
    return None


def _hunk_applies(hunk: DiffHunk, side: Side) -> bool:
    if side == "left":
        return hunk.kind in {DiffKind.DELETE, DiffKind.REPLACE} and bool(hunk.left.strip())
    return hunk.kind in {DiffKind.INSERT, DiffKind.REPLACE} and bool(hunk.right.strip())


def _snippet_for_side(hunk: DiffHunk, side: Side) -> str:
    return hunk.left if side == "left" else hunk.right


def _color_for(hunk: DiffHunk, side: Side) -> tuple[float, float, float]:
    if hunk.classification in {DiffClass.OCR_LIKELY, DiffClass.PUNCTUATION, DiffClass.WHITESPACE}:
        return _COLOR_CHANGE
    if side == "left":
        return _COLOR_DELETE if hunk.kind != DiffKind.REPLACE else _COLOR_DELETE
    return _COLOR_INSERT if hunk.kind != DiffKind.REPLACE else _COLOR_INSERT


def annotate_pdf_copy(
    source: bytes,
    result: CompareResult,
    side: Side,
    *,
    filter_mode: str = "all",
    original_name: str = "document.pdf",
) -> AnnotateOutcome:
    """
    Return an annotated PDF *copy* with highlights / sticky notes for diffs on that side.
    """
    import pymupdf  # type: ignore

    hunks = filter_hunks(result.hunks, filter_mode)
    side_hunks = [h for h in hunks if _hunk_applies(h, side)]

    doc = pymupdf.open(stream=source, filetype="pdf")
    annotations = 0
    fallback_notes = 0

    try:
        # Cover page note summarizing the annotation pass
        if doc.page_count == 0:
            return AnnotateOutcome(
                data=source,
                filename=_annotated_name(original_name, side),
                format="pdf",
                annotations=0,
                fallback_notes=0,
                supported=True,
                message="Empty PDF",
            )

        first = doc[0]
        summary = (
            f"Compare annotated COPY ({side}) — filter={filter_mode}. "
            f"{len(side_hunks)} difference(s) marked. Originals were not modified."
        )
        point = pymupdf.Point(36, 36)
        first.add_text_annot(point, summary)
        annotations += 1

        for hunk in side_hunks:
            snippet = _snippet_for_side(hunk, side)
            needles = _search_needles(snippet)
            page_i = _page_index(hunk, side)
            pages = (
                [doc[page_i]]
                if page_i is not None and 0 <= page_i < doc.page_count
                else list(doc)
            )
            color = _color_for(hunk, side)
            found = False
            for page in pages:
                for needle in needles:
                    try:
                        rects = page.search_for(needle, quads=False)
                    except Exception:  # noqa: BLE001
                        rects = []
                    if not rects:
                        continue
                    # Limit highlights per hunk to avoid flooding
                    for rect in rects[:8]:
                        annot = page.add_highlight_annot(rect)
                        annot.set_colors(stroke=color)
                        annot.set_info(
                            title=f"{hunk.id} · {hunk.classification.value}",
                            content=(
                                f"{hunk.kind.value}: {snippet[:200]}\n"
                                f"Reasons: {', '.join(hunk.reasons) or '—'}"
                            ),
                        )
                        annot.update()
                        annotations += 1
                        found = True
                    if found:
                        break
                if found:
                    break

            if not found:
                # Page-level sticky note when text layer missing / search failed
                page = pages[0] if pages else doc[0]
                y = 72 + (fallback_notes % 12) * 18
                note = page.add_text_annot(
                    pymupdf.Point(36, y),
                    (
                        f"[{hunk.id}] {hunk.kind.value}/{hunk.classification.value}: "
                        f"{snippet[:120] or '(empty)'}"
                    ),
                )
                note.set_colors(stroke=_COLOR_NOTE)
                note.update()
                annotations += 1
                fallback_notes += 1

        out = io.BytesIO()
        doc.save(out, garbage=3, deflate=True)
        data = out.getvalue()
    finally:
        doc.close()

    return AnnotateOutcome(
        data=data,
        filename=_annotated_name(original_name, side),
        format="pdf",
        annotations=annotations,
        fallback_notes=fallback_notes,
        supported=True,
        message=(
            f"Annotated {len(side_hunks)} hunk(s); "
            f"{fallback_notes} sticky-note fallback(s)"
        ),
    )


def annotate_docx_stub(
    source: bytes,
    result: CompareResult,
    side: Side,
    *,
    filter_mode: str = "all",
    original_name: str = "document.docx",
) -> AnnotateOutcome:
    """
    DOCX visual annotation is a follow-up. v1 returns unsupported with guidance.
    (We still never mutate the caller's bytes.)
    """
    _ = (source, result, side, filter_mode)
    return AnnotateOutcome(
        data=b"",
        filename=_annotated_name(original_name, side),
        format="docx",
        annotations=0,
        fallback_notes=0,
        supported=False,
        message=(
            "DOCX annotated copies are not implemented yet — "
            "use Mistakes PDF / HTML export for now. Follow-up: comments or tracked-change markup."
        ),
    )


def annotate_copy(
    source: bytes,
    suffix: str,
    result: CompareResult,
    side: Side,
    *,
    filter_mode: str = "all",
    original_name: str = "document",
) -> AnnotateOutcome:
    suffix = suffix.lower()
    if not suffix.startswith("."):
        suffix = f".{suffix}" if suffix else ""
    if suffix == ".pdf":
        return annotate_pdf_copy(
            source,
            result,
            side,
            filter_mode=filter_mode,
            original_name=original_name or "document.pdf",
        )
    if suffix == ".docx":
        return annotate_docx_stub(
            source,
            result,
            side,
            filter_mode=filter_mode,
            original_name=original_name or "document.docx",
        )
    return AnnotateOutcome(
        data=b"",
        filename=_annotated_name(original_name or f"document{suffix}", side),
        format=suffix.lstrip(".") or "unknown",
        annotations=0,
        fallback_notes=0,
        supported=False,
        message=f"Annotated copies for '{suffix or 'unknown'}' are not supported in v1 (PDF first).",
    )


def _annotated_name(original: str, side: Side) -> str:
    path_stem = original.rsplit("/", 1)[-1]
    if "." in path_stem:
        base, ext = path_stem.rsplit(".", 1)
        return f"{base}.annotated-{side}.{ext}"
    return f"{path_stem}.annotated-{side}"
