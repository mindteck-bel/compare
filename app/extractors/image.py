"""Image OCR extractor (png/jpg/webp/tiff)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

from app.compare.models import Anchor, ExtractedDocument, TextBlock
from app.extractors.base import Extractor
from app.extractors.ocr_engine import ocr_image


class ImageExtractor(Extractor):
    name = "image"
    extensions = (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff")

    def extract(
        self,
        path: Path,
        filename: str | None = None,
        *,
        text_only: bool = False,
    ) -> ExtractedDocument:
        name = filename or path.name
        warnings: list[str] = []

        if text_only:
            warnings.append(
                "Text-only mode: image file skipped (no OCR). "
                "Upload a text-bearing document or disable text-only."
            )
            return ExtractedDocument(
                filename=name,
                format=path.suffix.lower().lstrip(".") or "image",
                text="",
                blocks=[],
                meta={"ocr": False, "text_only": True, "skipped": True},
                warnings=warnings,
            )

        image = Image.open(path)
        image = ImageOps.exif_transpose(image)
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")

        text, engine = ocr_image(image)
        text = (text or "").strip()
        if not text:
            warnings.append("OCR produced no text from image")
        else:
            warnings.append(
                f"Text came entirely from OCR ({engine}); "
                "residual uncertainty is classified in the diff UI."
            )

        anchor = Anchor(kind="image", index=1, label=f"Image (OCR:{engine})", offset=0)
        return ExtractedDocument(
            filename=name,
            format=path.suffix.lower().lstrip(".") or "image",
            text=text,
            blocks=[TextBlock(text=text, anchor=anchor)] if text else [],
            meta={"ocr": True, "ocr_engine": engine, "size": image.size, "text_only": False},
            warnings=warnings,
        )
