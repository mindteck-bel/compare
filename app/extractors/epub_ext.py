"""EPUB extraction via ebooklib — chapter order."""

from __future__ import annotations

import re
from pathlib import Path

from ebooklib import ITEM_DOCUMENT, epub
from lxml import html as lxml_html

from app.compare.models import Anchor, ExtractedDocument, TextBlock
from app.extractors.base import Extractor, normalize_newlines


def _html_to_text(data: bytes, *, drop_images: bool = False) -> str:
    try:
        doc = lxml_html.fromstring(data)
    except Exception:  # noqa: BLE001
        return normalize_newlines(data.decode("utf-8", errors="ignore"))
    # Drop scripts/styles; optionally strip embedded images (text-only mode)
    drop_xpath = "//script|//style|//img|//svg|//image" if drop_images else "//script|//style"
    for bad in doc.xpath(drop_xpath):
        bad.drop_tree()
    text = doc.text_content() or ""
    text = normalize_newlines(text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


class EpubExtractor(Extractor):
    name = "epub"
    extensions = (".epub",)

    def extract(
        self,
        path: Path,
        filename: str | None = None,
        *,
        text_only: bool = False,
    ) -> ExtractedDocument:
        name = filename or path.name
        book = epub.read_epub(str(path))
        blocks: list[TextBlock] = []
        parts: list[str] = []
        offset = 0
        chapter = 0
        warnings: list[str] = []

        # Prefer spine order for reading order
        spine_ids = [item_id for item_id, _ in book.spine]
        items_by_id = {item.get_id(): item for item in book.get_items()}

        ordered = []
        for item_id in spine_ids:
            item = items_by_id.get(item_id)
            if item is not None and item.get_type() == ITEM_DOCUMENT:
                ordered.append(item)

        if not ordered:
            ordered = [i for i in book.get_items() if i.get_type() == ITEM_DOCUMENT]
            warnings.append("Spine empty; falling back to document item order")

        if text_only:
            warnings.append("Text-only mode: EPUB embedded images/SVG skipped")

        for item in ordered:
            text = _html_to_text(item.get_content(), drop_images=text_only)
            if not text:
                continue
            chapter += 1
            title = item.get_name() or f"Chapter {chapter}"
            anchor = Anchor(
                kind="chapter",
                index=chapter,
                label=f"Chapter {chapter}: {title}",
                offset=offset,
            )
            blocks.append(TextBlock(text=text, anchor=anchor))
            parts.append(text)
            offset += len(text) + 2

        return ExtractedDocument(
            filename=name,
            format="epub",
            text="\n\n".join(parts),
            blocks=blocks,
            meta={"chapters": chapter, "text_only": text_only},
            warnings=warnings,
        )
