"""PDF extraction: native text first, OCR for image/scanned pages."""

from __future__ import annotations

import logging
from pathlib import Path

import pdfplumber
from pdf2image import convert_from_path
from pypdf import PdfReader

from app.compare.models import Anchor, ExtractedDocument, TextBlock
from app.config import MAX_OCR_PAGES, NATIVE_TEXT_MIN_CHARS, OCR_DPI
from app.extractors.base import Extractor, collapse_soft_hyphens, normalize_newlines
from app.extractors.ocr_engine import ocr_image

logger = logging.getLogger(__name__)


def _page_needs_ocr(text: str) -> bool:
    cleaned = " ".join((text or "").split())
    if len(cleaned) < NATIVE_TEXT_MIN_CHARS:
        return True
    # High ratio of replacement/control chars suggests garbage extraction.
    bad = sum(1 for c in cleaned if ord(c) < 9 or c == "\ufffd")
    return bad / max(len(cleaned), 1) > 0.05


class PdfExtractor(Extractor):
    name = "pdf"
    extensions = (".pdf",)

    def extract(
        self,
        path: Path,
        filename: str | None = None,
        *,
        text_only: bool = False,
    ) -> ExtractedDocument:
        name = filename or path.name
        warnings: list[str] = []
        blocks: list[TextBlock] = []
        meta: dict = {
            "engine": "pdfplumber+pypdf",
            "ocr_pages": [],
            "native_pages": [],
            "ocr_engines": {},
            "text_only": text_only,
            "skipped_image_pages": [],
        }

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
        if ocr_indices and text_only:
            meta["skipped_image_pages"] = [i + 1 for i in ocr_indices]
            warnings.append(
                f"Text-only mode: skipped OCR for {len(ocr_indices)} image/empty page(s) "
                f"({', '.join(str(i + 1) for i in ocr_indices[:20])}"
                f"{'…' if len(ocr_indices) > 20 else ''}). Native text only."
            )
            ocr_indices = []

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
                        text, engine = ocr_image(images[0])
                        ocr_texts[idx] = text
                        meta["ocr_pages"].append(idx + 1)
                        meta["ocr_engines"][str(idx + 1)] = engine
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"OCR failed: {exc}")
                logger.exception("OCR failed for %s", path)

        offset = 0
        parts: list[str] = []
        for i, native in enumerate(native_pages):
            used_ocr = i in ocr_texts
            skipped = text_only and _page_needs_ocr(native) and i not in ocr_texts
            if used_ocr:
                text = ocr_texts[i]
            else:
                text = collapse_soft_hyphens(normalize_newlines(native)).strip()
            text = (text or "").strip()
            if not used_ocr and not skipped:
                meta["native_pages"].append(i + 1)
            eng = meta["ocr_engines"].get(str(i + 1))
            label = f"Page {i + 1}"
            if used_ocr:
                label += f" (OCR:{eng})" if eng else " (OCR)"
            elif skipped:
                label += " (skipped image/OCR)"
            anchor = Anchor(kind="page", index=i + 1, label=label, offset=offset)
            if text:
                blocks.append(TextBlock(text=text, anchor=anchor))
                parts.append(text)
                offset += len(text) + 2  # account for joining newlines
            elif skipped:
                warnings.append(
                    f"Page {i + 1}: no native text (image-only); skipped in text-only mode"
                )
            else:
                warnings.append(f"No text extracted from page {i + 1}")

        full = "\n\n".join(parts)
        if meta["ocr_pages"]:
            engines_used = sorted(set(meta["ocr_engines"].values()))
            warnings.append(
                f"OCR applied to pages: {', '.join(map(str, meta['ocr_pages']))}"
                + (f" via {', '.join(engines_used)}" if engines_used else "")
                + ". Residual OCR uncertainty is classified in the diff UI."
            )

        return ExtractedDocument(
            filename=name,
            format="pdf",
            text=full,
            blocks=blocks,
            meta=meta,
            warnings=warnings,
        )
