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

    def extract(self, path: Path, filename: str | None = None) -> ExtractedDocument:
        name = filename or path.name
        warnings: list[str] = []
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
            meta={"ocr": True, "ocr_engine": engine, "size": image.size},
            warnings=warnings,
        )
