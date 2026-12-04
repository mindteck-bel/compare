# Compare

Industry-minded document comparison: upload two files, extract text (native + OCR for scans/images), and review a detailed diff that **classifies** likely OCR/punctuation noise instead of silently ignoring it.

**Does not claim zero OCR errors.** Residual OCR uncertainty is visible in the UI (filters, reasons, export).

## Formats (v1)

| Format | Extraction | Notes |
|--------|------------|--------|
| PDF | Native text via pdfplumber/pypdf; per-page OCR when empty/low-quality | Poppler renders pages at 300 DPI → Tesseract 5 |
| DOCX | python-docx paragraphs + tables | Reading order preserved |
| EPUB | ebooklib spine order + lxml text | Chapter anchors |
| TXT | Encoding auto-detect | — |
| PNG / JPG / WEBP / TIFF | Tesseract OCR | Full-page OCR |

Architecture: pluggable extractors in `app/extractors/` — XLSX/PPTX can be added later without rewriting the compare pipeline.

## OCR stack

- **Poppler** (`pdftoppm`) via `pdf2image`
- **Tesseract 5** (`eng`) via `pytesseract`, OEM 3 / PSM 3
- Tradeoff: accurate and installable on Linux VMs; slower than cloud OCR APIs; struggles with heavy skew, handwriting, and some confusable glyphs (`O`/`0`, `l`/`1`/`I`). Those confusions are **classified** as `ocr_likely` in the diff.

## Diff classification

Differences are labeled:

- **substantive** — real content change
- **ocr_likely** — confusable glyphs, hyphenation joins, trailing `!`/`.` artifacts
- **punctuation** / **whitespace** — non-word noise

UI filters: All / Substantive / OCR-likely. Views: side-by-side and unified. Jump-to-diff + JSON/HTML export.

## Limits

- Max upload: **50 MB** per file (env `COMPARE_MAX_UPLOAD_BYTES`)
- OCR page cap: **100** image pages per PDF (`COMPARE_MAX_OCR_PAGES`)
- Sessions for export are in-memory (single-process demo); restart clears them
- English OCR trained data by default (`COMPARE_OCR_LANG`)

## Run locally

### System packages

```bash
# Debian/Ubuntu
sudo apt-get install -y tesseract-ocr tesseract-ocr-eng poppler-utils
```

### App

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# optional: regenerate fixtures
pip install reportlab && python scripts/generate_fixtures.py
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Open http://127.0.0.1:8000

### Tests

```bash
source .venv/bin/activate
pytest -q
```

## API

- `GET /api/health`
- `GET /api/formats`
- `POST /api/compare` — multipart fields `left`, `right`
- `GET /api/compare/{session_id}/export.json`
- `GET /api/compare/{session_id}/export.html`

## Project layout

```
app/
  api/           HTTP routes
  compare/       diff + OCR-noise classification
  extractors/    PDF, DOCX, EPUB, TXT, image
  export/        JSON/HTML reports
static/          Web UI
tests/           unit + API tests + fixtures
```
