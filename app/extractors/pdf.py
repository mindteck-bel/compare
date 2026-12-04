"""PDF extraction: native text first, OCR for image/scanned pages."""

from __future__ import annotations

import logging
from pathlib import Path

import pdfplumber
import pytesseract
from pdf2image import convert_from_path
from pypdf import PdfReader

from app.compare.models import Anchor, ExtractedDocument, TextBlock
from app.config import MAX_OCR_PAGES, NATIVE_TEXT_MIN_CHARS, OCR_DPI, OCR_LANG
from app.extractors.base import Extractor, collapse_soft_hyphens, normalize_newlines

logger = logging.getLogger(__name__)


def _page_needs_ocr(text: str) -> bool:
    cleaned = " ".join((text or "").split())
    if len(cleaned) < NATIVE_TEXT_MIN_CHARS:
        return True
    # High ratio of replacement/control chars suggests garbage extraction.
    bad = sum(1 for c in cleaned if ord(c) < 9 or c == "\ufffd")
    return bad / max(len(cleaned), 1) > 0.05


def _ocr_page_image(image) -> str:
    config = "--oem 3 --psm 3"
    return pytesseract.image_to_string(image, lang=OCR_LANG, config=config) or ""


class PdfExtractor(Extractor):
    name = "pdf"
    extensions = (".pdf",)

    def extract(self, path: Path, filename: str | None = None) -> ExtractedDocument:
        name = filename or path.name
        warnings: list[str] = []
        blocks: list[TextBlock] = []
        meta: dict = {"engine": "pdfplumber+pypdf", "ocr_pages": [], "native_pages": []}

        native_pages: list[str] = []
        try:
            with pdfplumber.open(path) as pdf:
                for i, page in enumerate(pdf.pages):
                    raw = page.extract_text() or ""
                    native_pages.append(raw)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"pdfplumber failed ({exc}); falling back to pypdf")
            reader = PdfReader(str(path))
            for page in reader.pages:
                native_pages.append(page.extract_text() or "")

        page_count = len(native_pages)
        meta["page_count"] = page_count
        ocr_indices = [i for i, t in enumerate(native_pages) if _page_needs_ocr(t)]

        ocr_texts: dict[int, str] = {}
        if ocr_indices:
            if len(ocr_indices) > MAX_OCR_PAGES:
                warnings.append(
                    f"OCR limited to first {MAX_OCR_PAGES} image pages "
                    f"(of {len(ocr_indices)} candidates)"
                )
                ocr_indices = ocr_indices[:MAX_OCR_PAGES]
            try:
                # Render only needed pages (1-based for pdf2image).
                for idx in ocr_indices:
                    images = convert_from_path(
                        str(path),
                        dpi=OCR_DPI,
                        first_page=idx + 1,
                        last_page=idx + 1,
                        fmt="png",
                    )
                    if images:
                        ocr_texts[idx] = _ocr_page_image(images[0])
                        meta["ocr_pages"].append(idx + 1)
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"OCR failed: {exc}")
                logger.exception("OCR failed for %s", path)

        offset = 0
        parts: list[str] = []
        for i, native in enumerate(native_pages):
            used_ocr = i in ocr_texts
            text = ocr_texts.get(i, native) if used_ocr else native
            text = collapse_soft_hyphens(normalize_newlines(text)).strip()
            if not used_ocr:
                meta["native_pages"].append(i + 1)
            label = f"Page {i + 1}" + (" (OCR)" if used_ocr else "")
            anchor = Anchor(kind="page", index=i + 1, label=label, offset=offset)
            if text:
                blocks.append(TextBlock(text=text, anchor=anchor))
                parts.append(text)
                offset += len(text) + 2  # account for joining newlines
            else:
                warnings.append(f"No text extracted from page {i + 1}")

        full = "\n\n".join(parts)
        if meta["ocr_pages"]:
            warnings.append(
                f"OCR applied to pages: {', '.join(map(str, meta['ocr_pages']))}. "
                "Residual OCR uncertainty is classified in the diff UI."
            )

        return ExtractedDocument(
            filename=name,
            format="pdf",
            text=full,
            blocks=blocks,
            meta=meta,
            warnings=warnings,
        )
