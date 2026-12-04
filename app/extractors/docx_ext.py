"""DOCX extraction via python-docx."""

from __future__ import annotations

from pathlib import Path

from docx import Document

from app.compare.models import Anchor, ExtractedDocument, TextBlock
from app.extractors.base import Extractor, normalize_newlines


class DocxExtractor(Extractor):
    name = "docx"
    extensions = (".docx",)

    def extract(
        self,
        path: Path,
        filename: str | None = None,
        *,
        text_only: bool = False,
    ) -> ExtractedDocument:
        name = filename or path.name
        doc = Document(str(path))
        blocks: list[TextBlock] = []
        parts: list[str] = []
        offset = 0
        para_idx = 0
        # DOCX already extracts native paragraph/table text only (no image OCR).
        _ = text_only

        for para in doc.paragraphs:
            text = normalize_newlines(para.text or "").strip()
            if not text:
                continue
            para_idx += 1
            anchor = Anchor(
                kind="paragraph",
                index=para_idx,
                label=f"Paragraph {para_idx}",
                offset=offset,
            )
            blocks.append(TextBlock(text=text, anchor=anchor))
            parts.append(text)
            offset += len(text) + 2

        # Tables: append cell text in reading order
        table_n = 0
        for table in doc.tables:
            table_n += 1
            rows: list[str] = []
            for row in table.rows:
                cells = [normalize_newlines(c.text or "").strip() for c in row.cells]
                cells = [c for c in cells if c]
                if cells:
                    rows.append(" | ".join(cells))
            if rows:
                text = "\n".join(rows)
                anchor = Anchor(
                    kind="paragraph",
                    index=para_idx + table_n,
                    label=f"Table {table_n}",
                    offset=offset,
                )
                blocks.append(TextBlock(text=text, anchor=anchor))
                parts.append(text)
                offset += len(text) + 2

        return ExtractedDocument(
            filename=name,
            format="docx",
            text="\n\n".join(parts),
            blocks=blocks,
            meta={"paragraphs": para_idx, "tables": table_n, "text_only": text_only},
            warnings=[],
        )
