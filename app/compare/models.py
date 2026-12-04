"""Shared data models for extraction and comparison."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class DiffKind(str, Enum):
    EQUAL = "equal"
    INSERT = "insert"
    DELETE = "delete"
    REPLACE = "replace"


class DiffClass(str, Enum):
    SUBSTANTIVE = "substantive"
    OCR_LIKELY = "ocr_likely"
    WHITESPACE = "whitespace"
    PUNCTUATION = "punctuation"


class Anchor(BaseModel):
    """Page/chapter location for navigation."""

    kind: Literal["page", "chapter", "paragraph", "image"] = "page"
    index: int = 0
    label: str = ""
    offset: int = 0  # character offset within the document text


class TextBlock(BaseModel):
    text: str
    anchor: Anchor


class ExtractedDocument(BaseModel):
    filename: str
    format: str
    text: str
    blocks: list[TextBlock] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class DiffHunk(BaseModel):
    id: str
    kind: DiffKind
    classification: DiffClass
    reasons: list[str] = Field(default_factory=list)
    left: str = ""
    right: str = ""
    left_context_before: str = ""
    left_context_after: str = ""
    right_context_before: str = ""
    right_context_after: str = ""
    left_offset: int = 0
    right_offset: int = 0
    left_anchor: Optional[Anchor] = None
    right_anchor: Optional[Anchor] = None


class DiffStats(BaseModel):
    total: int = 0
    substantive: int = 0
    ocr_likely: int = 0
    whitespace: int = 0
    punctuation: int = 0
    inserts: int = 0
    deletes: int = 0
    replaces: int = 0
    left_chars: int = 0
    right_chars: int = 0
    similarity: float = 0.0


class CompareResult(BaseModel):
    left: ExtractedDocument
    right: ExtractedDocument
    hunks: list[DiffHunk]
    stats: DiffStats
    unified: list[dict[str, Any]] = Field(default_factory=list)
