"""Application configuration and limits."""

from __future__ import annotations

import os
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = Path(os.environ.get("COMPARE_UPLOAD_DIR", BASE_DIR / ".uploads"))
MAX_UPLOAD_BYTES = int(os.environ.get("COMPARE_MAX_UPLOAD_BYTES", 50 * 1024 * 1024))
OCR_DPI = int(os.environ.get("COMPARE_OCR_DPI", 300))
OCR_LANG = os.environ.get("COMPARE_OCR_LANG", "eng")
# auto | ocria | rapidocr | tesseract —
# auto prefers OCRia-nano (LiteParse) when enabled+available, then RapidOCR, then Tesseract.
OCR_ENGINE = os.environ.get("COMPARE_OCR_ENGINE", "auto")
# Prefer/disable OCRia-nano via LiteParse (ignored when OCR_ENGINE forces another engine).
OCRIA_ENABLED = _env_bool("COMPARE_OCRIA_ENABLED", True)
# LiteParse OCR backend id / model package name (lit models pull <name>).
OCRIA_BACKEND = os.environ.get("COMPARE_OCRIA_BACKEND", "ocria-nano")
# RapidOCR model size: tiny | small | medium (accuracy-first default).
RAPIDOCR_MODEL = os.environ.get("COMPARE_RAPIDOCR_MODEL", "medium")
# Pages with fewer chars than this (and non-trivial page area) trigger OCR.
NATIVE_TEXT_MIN_CHARS = int(os.environ.get("COMPARE_NATIVE_TEXT_MIN_CHARS", 40))
MAX_OCR_PAGES = int(os.environ.get("COMPARE_MAX_OCR_PAGES", 100))

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".epub",
    ".txt",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".tif",
    ".tiff",
}

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
