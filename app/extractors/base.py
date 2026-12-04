"""Extractor protocol and helpers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from app.compare.models import ExtractedDocument


class Extractor(ABC):
    """Pluggable document text extractor."""

    name: str = "base"
    extensions: tuple[str, ...] = ()

    def supports(self, path: Path) -> bool:
        return path.suffix.lower() in self.extensions

    @abstractmethod
    def extract(
        self,
        path: Path,
        filename: str | None = None,
        *,
        text_only: bool = False,
    ) -> ExtractedDocument:
        raise NotImplementedError


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def collapse_soft_hyphens(text: str) -> str:
    """Join hyphenated line-breaks common in PDFs/OCR without removing real hyphens."""
    from app.extractors.ocr_postprocess import join_line_end_hyphens

    return join_line_end_hyphens(text)
