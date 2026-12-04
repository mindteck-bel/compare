"""Extractor registry — add new formats here."""

from __future__ import annotations

from pathlib import Path

from app.compare.models import ExtractedDocument
from app.config import ALLOWED_EXTENSIONS, MAX_UPLOAD_BYTES
from app.extractors.base import Extractor
from app.extractors.docx_ext import DocxExtractor
from app.extractors.epub_ext import EpubExtractor
from app.extractors.image import ImageExtractor
from app.extractors.pdf import PdfExtractor
from app.extractors.text import TextExtractor

# Optional stubs for future formats (not wired unless cheap/stable).
# XLSX / PPTX can plug in here later.


class UnsupportedFormatError(ValueError):
    pass


class FileTooLargeError(ValueError):
    pass


_EXTRACTORS: list[Extractor] = [
    PdfExtractor(),
    DocxExtractor(),
    EpubExtractor(),
    TextExtractor(),
    ImageExtractor(),
]


def list_formats() -> list[dict]:
    rows = []
    for ext in sorted(ALLOWED_EXTENSIONS):
        extractor = next((e for e in _EXTRACTORS if ext in e.extensions), None)
        rows.append(
            {
                "extension": ext,
                "extractor": extractor.name if extractor else None,
                "ocr_capable": extractor.name in {"pdf", "image"} if extractor else False,
            }
        )
    return rows


def extract_file(
    path: Path,
    filename: str | None = None,
    *,
    text_only: bool = False,
) -> ExtractedDocument:
    name = filename or path.name
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise UnsupportedFormatError(
            f"Unsupported format '{suffix}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
        )
    size = path.stat().st_size
    if size > MAX_UPLOAD_BYTES:
        raise FileTooLargeError(
            f"File exceeds limit of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB"
        )
    for extractor in _EXTRACTORS:
        if extractor.supports(Path(name)):
            return extractor.extract(path, filename=name, text_only=text_only)
    raise UnsupportedFormatError(f"No extractor for '{suffix}'")
