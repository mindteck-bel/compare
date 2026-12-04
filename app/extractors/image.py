"""Image OCR extractor (png/jpg/webp/tiff)."""

from __future__ import annotations

from pathlib import Path

import pytesseract
from PIL import Image, ImageOps

from app.compare.models import Anchor, ExtractedDocument, TextBlock
from app.config import OCR_LANG
from app.extractors.base import Extractor, normalize_newlines


class ImageExtractor(Extractor):
    name = "image"
    extensions = (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff")

    def extract(self, path: Path, filename: str | None = None) -> ExtractedDocument:
        name = filename or path.name
        warnings: list[str] = []
        image = Image.open(path)
        image = ImageOps.exif_transpose(image)
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")

        config = "--oem 3 --psm 3"
        text = pytesseract.image_to_string(image, lang=OCR_LANG, config=config) or ""
        text = normalize_newlines(text).strip()
        if not text:
            warnings.append("OCR produced no text from image")
        else:
            warnings.append(
                "Text came entirely from OCR; residual uncertainty is classified in the diff UI."
            )

        anchor = Anchor(kind="image", index=1, label="Image (OCR)", offset=0)
        return ExtractedDocument(
            filename=name,
            format=path.suffix.lower().lstrip(".") or "image",
            text=text,
            blocks=[TextBlock(text=text, anchor=anchor)] if text else [],
            meta={"ocr": True, "size": image.size},
            warnings=warnings,
        )
