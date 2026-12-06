"""Shared OCR: OCRia-nano (LiteParse) → RapidOCR → Tesseract."""

from __future__ import annotations

import io
import logging
import threading
from typing import Any

import numpy as np
from PIL import Image

from app.config import (
    OCR_DPI,
    OCR_ENGINE,
    OCR_LANG,
    OCRIA_BACKEND,
    OCRIA_ENABLED,
    RAPIDOCR_MODEL,
)
from app.extractors.ocr_postprocess import postprocess_ocr_text

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_rapid_engine: Any | None = None
_rapid_failed = False
_legacy_engine: Any | None = None
_legacy_failed = False
_ocria_parser: Any | None = None
_ocria_failed = False
_ocria_unavailable = False


def _pil_to_rgb_array(image: Image.Image) -> np.ndarray:
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    elif image.mode == "L":
        image = image.convert("RGB")
    return np.asarray(image)


def _pil_to_png_bytes(image: Image.Image) -> bytes:
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _join_rapid_txts(txts: Any) -> str:
    if not txts:
        return ""
    if isinstance(txts, str):
        return txts
    return "\n".join(str(t) for t in txts if t)


def ocria_models_installed(backend: str | None = None) -> bool:
    """True when LiteParse reports a complete OCRia model package."""
    name = (backend or OCRIA_BACKEND or "ocria-nano").strip()
    try:
        from liteparse import models  # type: ignore

        for pkg in models.list():
            if getattr(pkg, "name", None) == name and getattr(pkg, "complete", False):
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def _get_ocria_parser() -> Any | None:
    """Cached LiteParse parser configured for OCRia-nano."""
    global _ocria_parser, _ocria_failed, _ocria_unavailable
    if not OCRIA_ENABLED:
        return None
    if _ocria_failed or _ocria_unavailable:
        return None
    if _ocria_parser is not None:
        return _ocria_parser
    with _lock:
        if _ocria_failed or _ocria_unavailable:
            return None
        if _ocria_parser is not None:
            return _ocria_parser
        try:
            from liteparse import LiteParse  # type: ignore
        except Exception as exc:  # noqa: BLE001
            _ocria_unavailable = True
            logger.warning("LiteParse unavailable (%s); skipping OCRia", exc)
            return None

        if not ocria_models_installed(OCRIA_BACKEND):
            _ocria_unavailable = True
            logger.info(
                "OCRia models not installed (%s). "
                "Pull once with: lit models pull %s  "
                "(or: from liteparse import models; models.pull(%r)). "
                "Falling back to RapidOCR/Tesseract.",
                OCRIA_BACKEND,
                OCRIA_BACKEND,
                OCRIA_BACKEND,
            )
            return None

        try:
            _ocria_parser = LiteParse(
                ocr_enabled=True,
                ocr_backend=OCRIA_BACKEND,
                output_format="text",
                quiet=True,
                dpi=float(OCR_DPI),
            )
            logger.info("LiteParse OCRia engine ready (backend=%s)", OCRIA_BACKEND)
            return _ocria_parser
        except Exception as exc:  # noqa: BLE001
            _ocria_failed = True
            logger.warning("LiteParse/OCRia init failed (%s); will try RapidOCR", exc)
            return None


def _ocr_ocria(image: Image.Image) -> tuple[str, str] | None:
    parser = _get_ocria_parser()
    if parser is None:
        return None
    try:
        result = parser.parse(_pil_to_png_bytes(image))
        text = getattr(result, "text", None) or ""
        return postprocess_ocr_text(text), "ocria-nano"
    except Exception as exc:  # noqa: BLE001
        logger.warning("OCRia/LiteParse inference failed: %s", exc)
        return None


def _get_rapid_engine() -> Any | None:
    """Modern `rapidocr` package with ONNX Runtime (MEDIUM models by default)."""
    global _rapid_engine, _rapid_failed
    if _rapid_failed:
        return None
    if _rapid_engine is not None:
        return _rapid_engine
    with _lock:
        if _rapid_failed:
            return None
        if _rapid_engine is not None:
            return _rapid_engine
        try:
            from rapidocr import ModelType, RapidOCR  # type: ignore

            model = getattr(ModelType, RAPIDOCR_MODEL.upper(), ModelType.MEDIUM)
            _rapid_engine = RapidOCR(
                params={
                    "Det.model_type": model,
                    "Rec.model_type": model,
                }
            )
            logger.info("RapidOCR engine ready (model=%s)", model)
            return _rapid_engine
        except Exception as exc:  # noqa: BLE001
            _rapid_failed = True
            logger.warning("RapidOCR unavailable (%s); will try legacy/Tesseract", exc)
            return None


def _get_legacy_rapid_engine() -> Any | None:
    """Legacy `rapidocr_onnxruntime` package."""
    global _legacy_engine, _legacy_failed
    if _legacy_failed:
        return None
    if _legacy_engine is not None:
        return _legacy_engine
    with _lock:
        if _legacy_failed:
            return None
        if _legacy_engine is not None:
            return _legacy_engine
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore

            _legacy_engine = RapidOCR()
            logger.info("Legacy rapidocr_onnxruntime engine ready")
            return _legacy_engine
        except Exception as exc:  # noqa: BLE001
            _legacy_failed = True
            logger.warning("Legacy RapidOCR unavailable (%s)", exc)
            return None


def _ocr_rapid(image: Image.Image) -> tuple[str, str] | None:
    arr = _pil_to_rgb_array(image)
    engine = _get_rapid_engine()
    if engine is not None:
        try:
            result = engine(arr)
            text = _join_rapid_txts(getattr(result, "txts", None))
            if not text and isinstance(result, (list, tuple)):
                # Unexpected shape — ignore
                text = ""
            return postprocess_ocr_text(text), "rapidocr"
        except Exception as exc:  # noqa: BLE001
            logger.warning("RapidOCR inference failed: %s", exc)

    legacy = _get_legacy_rapid_engine()
    if legacy is not None:
        try:
            out = legacy(arr)
            # API: (result, elapse) where result is [[box, text, score], ...]
            if isinstance(out, tuple) and len(out) >= 1:
                rows = out[0]
            else:
                rows = out
            lines: list[str] = []
            if rows:
                for row in rows:
                    if isinstance(row, (list, tuple)) and len(row) >= 2:
                        lines.append(str(row[1]))
            return postprocess_ocr_text("\n".join(lines)), "rapidocr_onnxruntime"
        except Exception as exc:  # noqa: BLE001
            logger.warning("Legacy RapidOCR inference failed: %s", exc)
    return None


def _ocr_tesseract(image: Image.Image) -> str:
    import pytesseract

    config = "--oem 3 --psm 3"
    raw = pytesseract.image_to_string(image, lang=OCR_LANG, config=config) or ""
    return postprocess_ocr_text(raw)


def ocr_image(image: Image.Image) -> tuple[str, str]:
    """
    Run OCR on a PIL image.

    Returns (text, engine_name) where engine_name is one of:
    ocria-nano | rapidocr | rapidocr_onnxruntime | tesseract
    """
    preferred = (OCR_ENGINE or "auto").strip().lower()

    if preferred in {"tesseract", "tess"}:
        return _ocr_tesseract(image), "tesseract"

    want_ocria = preferred in {"auto", "ocria", "ocria-nano", "liteparse"}
    want_rapid = preferred in {"auto", "rapidocr", "rapid", "ocria", "ocria-nano", "liteparse"}

    if want_ocria and OCRIA_ENABLED:
        ocria = _ocr_ocria(image)
        if ocria is not None:
            return ocria
        if preferred in {"ocria", "ocria-nano", "liteparse"}:
            logger.warning("OCRia forced but failed; falling back to RapidOCR/Tesseract")

    if want_rapid:
        rapid = _ocr_rapid(image)
        if rapid is not None:
            return rapid
        if preferred in {"rapidocr", "rapid"}:
            logger.warning("RapidOCR forced but failed; falling back to Tesseract")

    return _ocr_tesseract(image), "tesseract"


def reset_ocr_engines_for_tests() -> None:
    """Clear cached engines (unit tests only)."""
    global _rapid_engine, _rapid_failed, _legacy_engine, _legacy_failed
    global _ocria_parser, _ocria_failed, _ocria_unavailable
    with _lock:
        _rapid_engine = None
        _rapid_failed = False
        _legacy_engine = None
        _legacy_failed = False
        _ocria_parser = None
        _ocria_failed = False
        _ocria_unavailable = False
