"""Word/character-aware document comparison."""

from __future__ import annotations

import difflib
import re
from typing import Iterable

from rapidfuzz.distance import Levenshtein

from app.compare.classify import classify_change
from app.compare.models import (
    Anchor,
    CompareResult,
    DiffClass,
    DiffHunk,
    DiffKind,
    DiffStats,
    ExtractedDocument,
)

_TOKEN_RE = re.compile(r"\s+|\w+|[^\w\s]", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def _anchor_at(doc: ExtractedDocument, offset: int) -> Anchor | None:
    if not doc.blocks:
        return None
    chosen = doc.blocks[0].anchor
    for block in doc.blocks:
        if block.anchor.offset <= offset:
            chosen = block.anchor
        else:
            break
    return chosen.model_copy(update={"offset": offset})


def _context(tokens: list[str], start: int, end: int, radius: int = 4) -> tuple[str, str]:
    before = "".join(tokens[max(0, start - radius) : start])
    after = "".join(tokens[end : min(len(tokens), end + radius)])
    return before, after


def compare_documents(
    left: ExtractedDocument,
    right: ExtractedDocument,
    context_radius: int = 4,
) -> CompareResult:
    left_tokens = tokenize(left.text)
    right_tokens = tokenize(right.text)
    matcher = difflib.SequenceMatcher(a=left_tokens, b=right_tokens, autojunk=False)

    hunks: list[DiffHunk] = []
    unified: list[dict] = []
    left_pos = 0
    right_pos = 0
    # Running char offsets
    left_offsets = _prefix_offsets(left_tokens)
    right_offsets = _prefix_offsets(right_tokens)

    hunk_id = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        left_chunk = "".join(left_tokens[i1:i2])
        right_chunk = "".join(right_tokens[j1:j2])
        l_before, l_after = _context(left_tokens, i1, i2, context_radius)
        r_before, r_after = _context(right_tokens, j1, j2, context_radius)
        l_off = left_offsets[i1] if i1 < len(left_offsets) else left_offsets[-1]
        r_off = right_offsets[j1] if j1 < len(right_offsets) else right_offsets[-1]

        if tag == "equal":
            unified.append(
                {
                    "kind": "equal",
                    "text": left_chunk,
                    "classification": None,
                }
            )
            left_pos, right_pos = i2, j2
            continue

        kind = {
            "insert": DiffKind.INSERT,
            "delete": DiffKind.DELETE,
            "replace": DiffKind.REPLACE,
        }[tag]

        # For replace, try finer char-level split when chunks are short
        sub_hunks = _maybe_split_replace(left_chunk, right_chunk, kind)
        for skind, sleft, sright in sub_hunks:
            classification, reasons = classify_change(sleft, sright)
            hunk_id += 1
            hid = f"h{hunk_id}"
            hunk = DiffHunk(
                id=hid,
                kind=skind,
                classification=classification,
                reasons=reasons,
                left=sleft,
                right=sright,
                left_context_before=l_before,
                left_context_after=l_after,
                right_context_before=r_before,
                right_context_after=r_after,
                left_offset=l_off,
                right_offset=r_off,
                left_anchor=_anchor_at(left, l_off),
                right_anchor=_anchor_at(right, r_off),
            )
            hunks.append(hunk)
            unified.append(
                {
                    "kind": skind.value,
                    "id": hid,
                    "left": sleft,
                    "right": sright,
                    "classification": classification.value,
                    "reasons": reasons,
                }
            )

        left_pos, right_pos = i2, j2

    stats = _compute_stats(hunks, left.text, right.text)
    return CompareResult(
        left=left,
        right=right,
        hunks=hunks,
        stats=stats,
        unified=unified,
    )


def _prefix_offsets(tokens: list[str]) -> list[int]:
    offsets = [0]
    total = 0
    for tok in tokens:
        total += len(tok)
        offsets.append(total)
    return offsets


def _maybe_split_replace(
    left: str, right: str, kind: DiffKind
) -> list[tuple[DiffKind, str, str]]:
    """
    Split replace hunks to character level so tiny mistakes are individually
    classified (prefer catching single-glyph edits over coarse word hunks).
    """
    if kind != DiffKind.REPLACE:
        return [(kind, left, right)]
    # Raise the ceiling so medium phrases still get glyph-level scrutiny.
    if len(left) + len(right) > 800:
        return [(DiffKind.REPLACE, left, right)]
    # Character-level opcodes for tighter classification
    sm = difflib.SequenceMatcher(a=left, b=right, autojunk=False)
    out: list[tuple[DiffKind, str, str]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        sk = {
            "insert": DiffKind.INSERT,
            "delete": DiffKind.DELETE,
            "replace": DiffKind.REPLACE,
        }[tag]
        out.append((sk, left[i1:i2], right[j1:j2]))
    return out or [(DiffKind.REPLACE, left, right)]


def _compute_stats(hunks: Iterable[DiffHunk], left_text: str, right_text: str) -> DiffStats:
    hunks = list(hunks)
    stats = DiffStats(
        total=len(hunks),
        left_chars=len(left_text),
        right_chars=len(right_text),
    )
    for h in hunks:
        if h.classification == DiffClass.SUBSTANTIVE:
            stats.substantive += 1
        elif h.classification == DiffClass.OCR_LIKELY:
            stats.ocr_likely += 1
        elif h.classification == DiffClass.WHITESPACE:
            stats.whitespace += 1
        elif h.classification == DiffClass.PUNCTUATION:
            stats.punctuation += 1
        if h.kind == DiffKind.INSERT:
            stats.inserts += 1
        elif h.kind == DiffKind.DELETE:
            stats.deletes += 1
        elif h.kind == DiffKind.REPLACE:
            stats.replaces += 1

    if left_text or right_text:
        dist = Levenshtein.distance(left_text, right_text)
        denom = max(len(left_text), len(right_text), 1)
        stats.similarity = round(1.0 - (dist / denom), 4)
    else:
        stats.similarity = 1.0
    return stats


def filter_hunks(
    hunks: list[DiffHunk],
    mode: str = "all",
) -> list[DiffHunk]:
    if mode == "substantive":
        return [h for h in hunks if h.classification == DiffClass.SUBSTANTIVE]
    if mode in {"ocr", "ocr_likely"}:
        return [
            h
            for h in hunks
            if h.classification
            in {DiffClass.OCR_LIKELY, DiffClass.PUNCTUATION, DiffClass.WHITESPACE}
        ]
    return hunks
