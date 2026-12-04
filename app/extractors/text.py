"""Plain text extractor."""

from __future__ import annotations

from pathlib import Path

from app.compare.models import Anchor, ExtractedDocument, TextBlock
from app.extractors.base import Extractor, normalize_newlines


class TextExtractor(Extractor):
    name = "text"
    extensions = (".txt",)

    def extract(
        self,
        path: Path,
        filename: str | None = None,
        *,
        text_only: bool = False,
    ) -> ExtractedDocument:
        name = filename or path.name
        raw = path.read_bytes()
        for enc in ("utf-8", "utf-16", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("utf-8", errors="replace")

        text = normalize_newlines(text)
        anchor = Anchor(kind="paragraph", index=1, label="Document", offset=0)
        return ExtractedDocument(
            filename=name,
            format="txt",
            text=text,
            blocks=[TextBlock(text=text, anchor=anchor)] if text else [],
            meta={"encoding_guess": "auto", "text_only": text_only},
            warnings=[],
        )
