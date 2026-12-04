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
    (",", "."),
    (";", ":"),
    ("'", '"'),
    ("`", "'"),
]

# Punctuation pairs that OCR frequently swaps (prefer ocr_likely over punctuation).
OCR_PUNCT_SWAPS = {
    frozenset({",", "."}),
    frozenset({";", ":"}),
    frozenset({"'", '"'}),
    frozenset({"'", "`"}),
    frozenset({'"', "`"}),
    frozenset({"-", "–"}),
    frozenset({"-", "—"}),
    frozenset({"!", "l"}),
    frozenset({"!", "1"}),
    frozenset({"!", "|"}),
}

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
            "`": "'",
        }
    )
    s = s.translate(trans)
    s = s.lower()
    return s


def _alnum_fold(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _fold_ocr(s))


def _whitespace_normalized(s: str) -> str:
    return " ".join(s.split())


def _strip_punct(s: str) -> str:
    return "".join(ch for ch in s if ch not in PUNCT_ONLY and not ch.isspace())


def _is_punct_or_empty(s: str) -> bool:
    return all(ch in PUNCT_ONLY or ch.isspace() for ch in s)


def _strip_hyphens(s: str) -> str:
    return re.sub(r"[\-\u00ad\u2010\u2011\u2013\u2014]", "", s)


def _hyphenation_equivalent(a: str, b: str) -> bool:
    # Soft hyphen / line-break hyphen present, or hyphenation join residue.
    markers = bool(
        re.search(r"\w-\s+\w", a)
        or re.search(r"\w-\s+\w", b)
        or "\u00ad" in a + b
        or re.search(r"\w-\n\w", a)
        or re.search(r"\w-\n\w", b)
    )
    if not markers:
        return False
    a2 = re.sub(r"(\w)-\s+(\w)", r"\1\2", a)
    b2 = re.sub(r"(\w)-\s+(\w)", r"\1\2", b)
    a2 = _strip_hyphens(a2)
    b2 = _strip_hyphens(b2)
    return _alnum_fold(a2) == _alnum_fold(b2) and _alnum_fold(a2) != ""


def _hyphen_merge_equivalent(a: str, b: str) -> bool:
    """
    Detect missing/extra hyphens or bad merges:
    well-known ↔ wellknown, well-known ↔ well known, state-of-the-art ↔ stateoftheart
    """
    if a == b:
        return False
    a_alnum = _alnum_fold(a)
    b_alnum = _alnum_fold(b)
    if not a_alnum or a_alnum != b_alnum:
        return False
    a_has_hyphen = bool(re.search(r"[\-\u00ad\u2010\u2011]", a))
    b_has_hyphen = bool(re.search(r"[\-\u00ad\u2010\u2011]", b))
    if a_has_hyphen != b_has_hyphen:
        return True
    if a_has_hyphen and b_has_hyphen:
        # Same letters; hyphen placement differs (well-known vs wellknown-form already equal)
        return _strip_hyphens(a) != a or _strip_hyphens(b) != b
    # No hyphen: space merge (well known ↔ wellknown)
    a_ws = _whitespace_normalized(a)
    b_ws = _whitespace_normalized(b)
    return a_ws.replace(" ", "") == b_ws.replace(" ", "") and a_ws != b_ws


def _looks_like_real_digit_or_typo(a: str, b: str) -> bool:
    """
    Tiny mistakes that must stay substantive: digit value changes, non-confusable typos.
    Example: 100→101, cat→car, amount 5→6.

    If OCR folding already makes the strings equal (O/0, l/1), this is NOT a real typo.
    """
    if not a or not b:
        return False
    if abs(len(a) - len(b)) > 2:
        return False
    # Confusable-equal after fold → OCR noise, not a tiny real mistake
    if _alnum_fold(a) == _alnum_fold(b) and _alnum_fold(a) != "":
        return False

    dig_a = re.sub(r"\D", "", a)
    dig_b = re.sub(r"\D", "", b)
    if dig_a and dig_b and dig_a != dig_b:
        return True

    # Single-letter substitution outside confusable set
    if len(a) == len(b) and len(a) <= 32:
        diffs = [(ca, cb) for ca, cb in zip(a, b) if ca != cb]
        if len(diffs) == 1:
            ca, cb = diffs[0]
            confusable_lower = {
                frozenset({"l", "1"}),
                frozenset({"i", "1"}),
                frozenset({"l", "i"}),
                frozenset({"o", "0"}),
                frozenset({"s", "5"}),
                frozenset({"b", "8"}),
                frozenset({"z", "2"}),
                frozenset({"g", "9"}),
                frozenset({",", "."}),
                frozenset({";", ":"}),
            }
            if frozenset({ca.lower(), cb.lower()}) not in confusable_lower:
                return True
    return False


def _punctuation_ocr_artifact(a: str, b: str) -> list[str] | None:
    """
    Classify comma/period and similar OCR punctuation mistakes as ocr_likely.
    Returns reasons list, or None if not a punct OCR artifact.
    """
    if not a and not b:
        return None

    # Pure punctuation swap of confusable glyphs
    if _is_punct_or_empty(a) and _is_punct_or_empty(b):
        aa = a.strip()
        bb = b.strip()
        if len(aa) == 1 and len(bb) == 1 and frozenset({aa, bb}) in OCR_PUNCT_SWAPS:
            return [f"OCR punctuation swap '{aa}'/'{bb}'"]

    # Same stem; only punctuation differs — check for OCR-prone swaps
    if _strip_punct(a) == _strip_punct(b) and _strip_punct(a) != "":
        # Extract punct sequences
        pa = "".join(ch for ch in a if ch in PUNCT_ONLY)
        pb = "".join(ch for ch in b if ch in PUNCT_ONLY)
        if pa == pb:
            return None
        # Single-char punct difference that looks like OCR
        if abs(len(pa) - len(pb)) <= 1:
            for pair in OCR_PUNCT_SWAPS:
                chars = list(pair)
                if (chars[0] in pa or chars[0] in pb) and (chars[1] in pa or chars[1] in pb):
                    return [f"OCR punctuation artifact {'/'.join(sorted(pair))}"]
            # Missing/extra comma or period only
            if {pa, pb} <= {",", ".", "", ";", ":", "!", "?", "'", '"', ",,", ".."}:
                return ["OCR comma/punctuation noise"]

    # Trailing punctuation already handled separately; mid-string single punct insert
    if _alnum_fold(a) == _alnum_fold(b) and _alnum_fold(a):
        only_punct_diff = _strip_punct(_whitespace_normalized(a)) == _strip_punct(
            _whitespace_normalized(b)
        )
        if only_punct_diff and a.replace(" ", "") != b.replace(" ", ""):
            return ["OCR punctuation around identical stem"]

    return None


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
        frozenset({",", "."}),
        frozenset({";", ":"}),
        frozenset({"!", "l"}),
        frozenset({"!", "1"}),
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
        if tag in {"insert", "delete"} and {left_chunk, right_chunk} <= {"", "-", " ", ",", "."}:
            sm_ok = True
            continue
        # Multi-char OCR merges
        if {left_chunk, right_chunk} in [
            {"rn", "m"},
            {"m", "rn"},
            {"cl", "d"},
            {"d", "cl"},
            {"vv", "w"},
            {"w", "vv"},
        ]:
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

    # Tiny real mistakes first: never bury digit/value or non-confusable typos as OCR noise.
    if _looks_like_real_digit_or_typo(left, right):
        return DiffClass.SUBSTANTIVE, ["tiny content change"]

    if _whitespace_normalized(left) == _whitespace_normalized(right):
        return DiffClass.WHITESPACE, ["whitespace-only"]

    if _is_punct_or_empty(left) and _is_punct_or_empty(right):
        punct_ocr = _punctuation_ocr_artifact(left, right)
        if punct_ocr:
            return DiffClass.OCR_LIKELY, punct_ocr
        return DiffClass.PUNCTUATION, ["punctuation-only"]

    # Hyphenation / soft line-break joins before punctuation stripping
    if _hyphenation_equivalent(left, right):
        return DiffClass.OCR_LIKELY, ["hyphenation / line-break join"]

    # Missing hyphens / bad merges (wellknown vs well-known)
    if _hyphen_merge_equivalent(left, right):
        return DiffClass.OCR_LIKELY, ["hyphenation merge / missing hyphen"]

    # Common OCR: missing/extra trailing punctuation
    for punct in ("!", ".", ",", ";", ":", "'", '"', "?"):
        if left.rstrip(punct) == right.rstrip(punct) and (
            left.endswith(punct) != right.endswith(punct)
        ):
            return DiffClass.OCR_LIKELY, [f"trailing '{punct}' OCR/punctuation artifact"]

    # Comma/period and similar OCR punctuation artifacts
    punct_ocr = _punctuation_ocr_artifact(left, right)
    if punct_ocr:
        return DiffClass.OCR_LIKELY, punct_ocr

    # Punctuation added/removed around same stem (e.g. Hello, vs Hello.)
    # Still surfaced in the UI under punctuation — never dropped.
    if _strip_punct(left) == _strip_punct(right) and _strip_punct(left) != "":
        return DiffClass.PUNCTUATION, ["punctuation around identical stem"]

    # Character-confusable OCR after folding (O/0, l/1, …)
    if _alnum_fold(left) == _alnum_fold(right) and _alnum_fold(left) != "":
        # Prefer hyphen/merge reason when spaces or hyphens differ
        if _hyphen_merge_equivalent(left, right) or ("-" in left) != ("-" in right):
            return DiffClass.OCR_LIKELY, ["hyphenation merge / missing hyphen"]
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
