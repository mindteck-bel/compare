"""Export compare results as JSON and HTML."""

from __future__ import annotations

import html
import json
from typing import Any

from app.compare.models import CompareResult, DiffClass


def to_json_report(result: CompareResult) -> str:
    payload: dict[str, Any] = {
        "left": {
            "filename": result.left.filename,
            "format": result.left.format,
            "warnings": result.left.warnings,
            "meta": result.left.meta,
            "char_count": len(result.left.text),
        },
        "right": {
            "filename": result.right.filename,
            "format": result.right.format,
            "warnings": result.right.warnings,
            "meta": result.right.meta,
            "char_count": len(result.right.text),
        },
        "stats": result.stats.model_dump(),
        "hunks": [h.model_dump(mode="json") for h in result.hunks],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def to_html_report(result: CompareResult) -> str:
    rows = []
    for h in result.hunks:
        cls = h.classification.value
        rows.append(
            "<tr class='{cls}'>"
            "<td>{id}</td><td>{kind}</td><td>{cls}</td>"
            "<td><code>{left}</code></td><td><code>{right}</code></td>"
            "<td>{reasons}</td></tr>".format(
                id=html.escape(h.id),
                kind=html.escape(h.kind.value),
                cls=html.escape(cls),
                left=html.escape(h.left),
                right=html.escape(h.right),
                reasons=html.escape(", ".join(h.reasons)),
            )
        )

    def esc(s: str) -> str:
        return html.escape(s)

    stats = result.stats
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>Compare report — {esc(result.left.filename)} vs {esc(result.right.filename)}</title>
<style>
body {{ font-family: "IBM Plex Sans", "Source Sans 3", sans-serif; margin: 2rem; color: #1a1f1c; background: #f3f0e8; }}
h1 {{ font-family: "Fraunces", Georgia, serif; font-weight: 550; }}
table {{ border-collapse: collapse; width: 100%; background: #fffdf8; }}
th, td {{ border: 1px solid #d4cfc2; padding: 0.45rem 0.6rem; vertical-align: top; font-size: 0.9rem; }}
th {{ background: #e7e1d4; text-align: left; }}
tr.substantive {{ background: #ffe8e2; }}
tr.ocr_likely {{ background: #fff4d6; }}
tr.whitespace, tr.punctuation {{ background: #eef2ee; }}
code {{ white-space: pre-wrap; font-family: "IBM Plex Mono", ui-monospace, monospace; }}
.stats span {{ display: inline-block; margin-right: 1rem; }}
</style>
</head>
<body>
<h1>Document compare report</h1>
<p><strong>{esc(result.left.filename)}</strong> ↔ <strong>{esc(result.right.filename)}</strong></p>
<p class="stats">
  <span>Total: {stats.total}</span>
  <span>Substantive: {stats.substantive}</span>
  <span>OCR-likely: {stats.ocr_likely}</span>
  <span>Punctuation: {stats.punctuation}</span>
  <span>Whitespace: {stats.whitespace}</span>
  <span>Similarity: {stats.similarity:.2%}</span>
</p>
<p><em>OCR-likely rows are probable artifacts (e.g. l/1, O/0), not silently ignored.
Residual OCR uncertainty remains — review highlighted rows.</em></p>
<table>
<thead><tr><th>ID</th><th>Kind</th><th>Class</th><th>Left</th><th>Right</th><th>Reasons</th></tr></thead>
<tbody>
{''.join(rows) if rows else '<tr><td colspan="6">No differences</td></tr>'}
</tbody>
</table>
</body>
</html>
"""
