"""Post-process OCR text: hyphenation joins, punctuation spacing, soft hyphens."""

from __future__ import annotations

import re
import unicodedata

from app.extractors.base import normalize_newlines

# Line-end hyphenation: "inter-\nnational" → "international"
_LINE_END_HYPHEN = re.compile(r"(\w)[\-\u2010\u2011]\n+(\w)", re.UNICODE)
# Soft hyphen or hyphen + spaces before newline leftovers
_SOFT_HYPHEN_JOIN = re.compile(r"(\w)\u00ad\s*(\w)", re.UNICODE)
# Hyphen at end of line with trailing spaces then next word
_HYPHEN_SPACE_BREAK = re.compile(r"(\w)[\-\u2010\u2011][ \t]*\n+[ \t]*(\w)", re.UNICODE)
# Space before punctuation (OCR often inserts "word ,")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?])")
# Missing space after sentence/clause punctuation before a letter
_MISSING_SPACE_AFTER_PUNCT = re.compile(r"([,.;:!?])([A-Za-z])")
# Collapse runs of spaces/tabs (keep newlines)
_MULTI_SPACE = re.compile(r"[ \t]{2,}")
# Spurious hyphen mid-token from bad line joins already handled; fix "word- word" → prefer join when both sides are lowercase letter continuations
_FALSE_HYPHEN_SPACE = re.compile(r"(?<=[a-z])-\s+(?=[a-z])")


def join_line_end_hyphens(text: str) -> str:
    """Join words split by hyphenation at line ends."""
    prev = None
    while prev != text:
        prev = text
        text = _HYPHEN_SPACE_BREAK.sub(r"\1\2", text)
        text = _LINE_END_HYPHEN.sub(r"\1\2", text)
        text = _SOFT_HYPHEN_JOIN.sub(r"\1\2", text)
    return text


def fix_false_hyphen_gaps(text: str) -> str:
    """
    Join 'word- word' continuations that OCR left with a space after a soft hyphen.

    Does not touch capitalized second halves (likely real compounds like 'New- York'
    are rarer in OCR noise than 'inter- national').
    """
    return _FALSE_HYPHEN_SPACE.sub("", text)


def normalize_ocr_punctuation_spacing(text: str) -> str:
    text = _SPACE_BEFORE_PUNCT.sub(r"\1", text)
    text = _MISSING_SPACE_AFTER_PUNCT.sub(r"\1 \2", text)
    text = _MULTI_SPACE.sub(" ", text)
    return text


def postprocess_ocr_text(text: str) -> str:
    """
    Clean OCR output for comparison.

    - Normalize newlines / Unicode
    - Join line-end and soft hyphenation
    - Fix common punctuation spacing artifacts
    - Strip leftover soft hyphens
    """
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = normalize_newlines(text)
    text = join_line_end_hyphens(text)
    text = fix_false_hyphen_gaps(text)
    text = text.replace("\u00ad", "")
    text = normalize_ocr_punctuation_spacing(text)
    # Trim trailing spaces on each line
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return text.strip()
