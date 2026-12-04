# Compare

Industry-minded document comparison: upload two files, extract text (native + OCR for scans/images), and review a detailed diff that **classifies** likely OCR/punctuation noise instead of silently ignoring it.

**Does not claim zero OCR errors.** Residual OCR uncertainty is visible in the UI (filters, reasons, export). Tiny real content changes (single-digit / single-letter typos) stay **substantive**.

## Formats (v1)

| Format | Extraction | Notes |
|--------|------------|--------|
| PDF | Native text via pdfplumber/pypdf; per-page OCR when empty/low-quality | Poppler @ 300 DPI → RapidOCR (primary) / Tesseract fallback |
| DOCX | python-docx paragraphs + tables | Reading order preserved |
| EPUB | ebooklib spine order + lxml text | Chapter anchors |
| TXT | Encoding auto-detect | — |
| PNG / JPG / WEBP / TIFF | RapidOCR (primary) / Tesseract fallback | Full-page OCR + post-process |

Architecture: pluggable extractors in `app/extractors/` — XLSX/PPTX can be added later without rewriting the compare pipeline.

## OCR stack

**Primary (accuracy-first):** [RapidOCR](https://github.com/RapidAI/RapidOCR) via `rapidocr` + `onnxruntime` (PP-OCRv6 **medium** det/rec by default).

**Fallback:** Tesseract 5 (`eng`) via `pytesseract`, OEM 3 / PSM 3 — used automatically if RapidOCR is not installed or fails at runtime.

**Render:** Poppler (`pdftoppm`) via `pdf2image` at 300 DPI (`COMPARE_OCR_DPI`).

**Post-process (OCR text):**

- Join line-end hyphenation (`inter-\nnational` → `international`)
- Soft-hyphen cleanup and false `word- word` joins
- Punctuation spacing fixes (`Hello ,` → `Hello,`)

**Env knobs:**

| Variable | Default | Meaning |
|----------|---------|---------|
| `COMPARE_OCR_ENGINE` | `auto` | `auto` / `rapidocr` / `tesseract` |
| `COMPARE_RAPIDOCR_MODEL` | `medium` | `tiny` / `small` / `medium` |
| `COMPARE_OCR_DPI` | `300` | PDF rasterization DPI |
| `COMPARE_OCR_LANG` | `eng` | Tesseract language (fallback) |

Tradeoff: RapidOCR medium models are heavier on first download/run but prefer accuracy over speed. Confusable glyphs (`O`/`0`, `l`/`1`/`I`), hyphen merges, and comma/period swaps are **classified** as `ocr_likely` in the diff — never silently dropped.

## Diff classification

Differences are labeled:

- **substantive** — real content change, including tiny typos/digit edits
- **ocr_likely** — confusable glyphs, hyphenation joins/merges, trailing `!`/`.` / comma↔period artifacts
- **punctuation** / **whitespace** — non-word noise (still listed in the UI)

UI filters: All / Substantive / OCR-likely. Views: side-by-side and unified. Jump-to-diff + JSON/HTML/Mistakes PDF + annotated PDF copies. Replace hunks are split to character level so single-glyph mistakes surface individually.

## Text-only mode

Docs often embed images. Use **Text only** in the UI (or `text_only=true` on `POST /api/compare`) to:

- Skip OCR for image-only / empty PDF pages (native text only)
- Skip standalone image uploads (no OCR)
- Strip EPUB embedded `<img>` / SVG when extracting chapter text

DOCX already uses native paragraph/table text (no image OCR).

## Mistakes PDF report

After a compare session, download **Mistakes PDF** (`GET /api/compare/{session_id}/export.mistakes.pdf`):

- Groups differences by **page** (PDF) or **chapter/section** (DOCX/EPUB)
- Lists classification, left/right snippets, optional misspelling-style word pairs, reasons
- Honors the same All / Substantive / OCR-likely filter as other exports

Local-only app — no cloud hosting.

## Annotated document copies

After compare, download **Annotated left** / **Annotated right** — highlighted *copies* of both uploads so you can review diffs on each file later.

- **PDF (v1):** PyMuPDF highlights deletions (left) / insertions (right) / changes; sticky notes when the text layer cannot be matched (common on scans). Page-aware via diff anchors.
- **Originals are never overwritten** — annotation runs on in-memory copies kept for the session.
- **Filter:** same All / Substantive / OCR-likely control as other exports (`?filter=`).
- **DOCX:** not annotated yet (API returns `501` with a follow-up note). Use Mistakes PDF / HTML meanwhile.

API: `GET /api/compare/{session_id}/annotated/{left|right}?filter=all|substantive|ocr`

## Limits

- Max upload: **50 MB** per file (env `COMPARE_MAX_UPLOAD_BYTES`)
- OCR page cap: **100** image pages per PDF (`COMPARE_MAX_OCR_PAGES`)
- Sessions for export are in-memory (single-process demo); restart clears them
- English OCR trained data by default for Tesseract fallback (`COMPARE_OCR_LANG`)

## Run locally

### System packages

```bash
# Debian/Ubuntu — Poppler always; Tesseract kept as solid fallback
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

If `rapidocr` / `onnxruntime` fail to install in your environment, the app still runs with Tesseract as long as `pytesseract` and system `tesseract-ocr` are available.

### Tests

```bash
source .venv/bin/activate
pytest -q
```

RapidOCR unit tests mock the engine so CI does not need model downloads. Integration OCR tests use whatever engine is available on the machine.

## API

- `GET /api/health`
- `GET /api/formats`
- `POST /api/compare` — multipart fields `left`, `right`, optional `text_only` (`true`/`false`)
- `GET /api/compare/{session_id}/export.json`
- `GET /api/compare/{session_id}/export.html`
- `GET /api/compare/{session_id}/export.mistakes.pdf` — page/section-grouped mistakes report
- `GET /api/compare/{session_id}/annotated/{left|right}` — annotated PDF *copies* (filter query supported)

## Project layout

```
app/
  api/           HTTP routes
  compare/       diff + OCR-noise classification
  extractors/    PDF, DOCX, EPUB, TXT, image + shared OCR engine/postprocess
  export/        JSON/HTML + Mistakes PDF + annotated PDF copies
static/          Web UI
tests/           unit + API tests + fixtures
```
