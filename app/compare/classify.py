"""Classify diff hunks as substantive vs OCR/punctuation/whitespace noise."""

from __future__ import annotations

import difflib
import re
import unicodedata

from app.compare.models import DiffClass

# Common OCR confusions (bidirectional).
OCR_CHAR_PAIRS = [
    ("l", "1"),
    ("I", "1"),
    ("l", "I"),
    ("O", "0"),
    ("o", "0"),
    ("S", "5"),
    ("B", "8"),
    ("Z", "2"),
    ("g", "9"),
    ("rn", "m"),
    ("cl", "d"),
    ("vv", "w"),
]

PUNCT_ONLY = set(".,;:!?\"'`“”‘’()[]{}…—–-_/\\|@#$%^&*+=<>~")


def _fold_ocr(s: str) -> str:
    """Normalize string for OCR-similarity comparison."""
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("\u00ad", "")  # soft hyphen
    # Map confusable glyphs to canonical forms
    trans = str.maketrans(
        {
            "1": "l",
            "I": "l",
            "|": "l",
            "0": "o",
            "O": "o",
            "5": "s",
            "S": "s",
            "8": "b",
            "B": "b",
            "2": "z",
            "Z": "z",
            "9": "g",
            "“": '"',
            "”": '"',
            "‘": "'",
            "’": "'",
            "–": "-",
            "—": "-",
            "…": "...",
        }
    )
    s = s.translate(trans)
    s = s.lower()
    # Drop pure punctuation differences later; keep letters/digits/space for fold.
    return s


def _alnum_fold(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _fold_ocr(s))


def _whitespace_normalized(s: str) -> str:
    return " ".join(s.split())


def _strip_punct(s: str) -> str:
    return "".join(ch for ch in s if ch not in PUNCT_ONLY and not ch.isspace())


def _is_punct_or_empty(s: str) -> bool:
    return all(ch in PUNCT_ONLY or ch.isspace() for ch in s)


def _hyphenation_equivalent(a: str, b: str) -> bool:
    # Only treat as hyphenation when a soft hyphen / line-break hyphen is present.
    if not (re.search(r"\w-\s+\w", a) or re.search(r"\w-\s+\w", b) or "\u00ad" in a + b):
        return False
    a2 = re.sub(r"(\w)-\s+(\w)", r"\1\2", a)
    b2 = re.sub(r"(\w)-\s+(\w)", r"\1\2", b)
    a2 = a2.replace("\u00ad", "").replace("-", "")
    b2 = b2.replace("\u00ad", "").replace("-", "")
    return _alnum_fold(a2) == _alnum_fold(b2) and _alnum_fold(a2) != ""


def _only_confusable_edits(a: str, b: str) -> bool:
    """True when Levenshtein alignment only swaps known OCR confusable glyphs."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 2:
        return False
    sm_ok = False
    pairs = {
        frozenset({"l", "1"}),
        frozenset({"i", "1"}),
        frozenset({"l", "i"}),
        frozenset({"o", "0"}),
        frozenset({"s", "5"}),
        frozenset({"b", "8"}),
        frozenset({"z", "2"}),
        frozenset({"g", "9"}),
    }
    matcher = difflib.SequenceMatcher(a=a.lower(), b=b.lower(), autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        left_chunk = a.lower()[i1:i2]
        right_chunk = b.lower()[j1:j2]
        if tag == "replace" and len(left_chunk) == 1 and len(right_chunk) == 1:
            if frozenset({left_chunk, right_chunk}) in pairs:
                sm_ok = True
                continue
            return False
        if tag in {"insert", "delete"} and {left_chunk, right_chunk} <= {"", "-", " "}:
            sm_ok = True
            continue
        # Multi-char OCR merges
        if {left_chunk, right_chunk} in [{"rn", "m"}, {"m", "rn"}, {"cl", "d"}, {"d", "cl"}, {"vv", "w"}, {"w", "vv"}]:
            sm_ok = True
            continue
        return False
    return sm_ok


def classify_change(left: str, right: str) -> tuple[DiffClass, list[str]]:
    """
    Return classification + human-readable reasons.
    Empty side is fine (insert/delete).
    """
    reasons: list[str] = []
    left = left or ""
    right = right or ""

    if left == right:
        return DiffClass.SUBSTANTIVE, []  # should not be called for equals

    if _whitespace_normalized(left) == _whitespace_normalized(right):
        return DiffClass.WHITESPACE, ["whitespace-only"]

    if _is_punct_or_empty(left) and _is_punct_or_empty(right):
        return DiffClass.PUNCTUATION, ["punctuation-only"]

    # Hyphenation / soft line-break joins before punctuation stripping
    if _hyphenation_equivalent(left, right):
        return DiffClass.OCR_LIKELY, ["hyphenation / line-break join"]

    # Common OCR: missing/extra trailing punctuation
    for punct in ("!", ".", ",", ";", ":", "'", '"'):
        if left.rstrip(punct) == right.rstrip(punct) and (
            left.endswith(punct) != right.endswith(punct)
        ):
            return DiffClass.OCR_LIKELY, [f"trailing '{punct}' OCR/punctuation artifact"]

    # Punctuation added/removed around same stem (e.g. Hello, vs Hello.)
    if _strip_punct(left) == _strip_punct(right) and _strip_punct(left) != "":
        return DiffClass.PUNCTUATION, ["punctuation around identical stem"]

    # Character-confusable OCR after folding (O/0, l/1, …)
    if _alnum_fold(left) == _alnum_fold(right) and _alnum_fold(left) != "":
        for a, b in OCR_CHAR_PAIRS:
            if (a in left or a in right) and (b in left or b in right):
                reasons.append(f"OCR confusable '{a}'/'{b}'")
        if not reasons:
            reasons.append("OCR confusable characters after normalization")
        return DiffClass.OCR_LIKELY, reasons

    # Near-identical short tokens — only if edits are known confusables
    # (avoids treating 100→150 as OCR noise)
    if abs(len(left) - len(right)) <= 2 and max(len(left), len(right)) <= 32:
        lf, rf = _fold_ocr(left), _fold_ocr(right)
        if lf == rf:
            return DiffClass.OCR_LIKELY, ["folded OCR forms match"]
        if _only_confusable_edits(left, right):
            return DiffClass.OCR_LIKELY, ["single-character OCR substitution"]

    return DiffClass.SUBSTANTIVE, ["content differs"]


def _edit_distance_le(a: str, b: str, limit: int) -> bool:
    if abs(len(a) - len(b)) > limit:
        return False
    # Banded DP
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        row_min = i
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            row_min = min(row_min, cur[j])
        if row_min > limit:
            return False
        prev = cur
    return prev[-1] <= limit
