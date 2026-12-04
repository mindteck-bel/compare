"""Shared OCR: RapidOCR primary (accuracy-first), Tesseract fallback."""

from __future__ import annotations

import logging
import threading
from typing import Any

import numpy as np
from PIL import Image

from app.config import OCR_ENGINE, OCR_LANG, RAPIDOCR_MODEL
from app.extractors.ocr_postprocess import postprocess_ocr_text

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_rapid_engine: Any | None = None
_rapid_failed = False
_legacy_engine: Any | None = None
_legacy_failed = False


def _pil_to_rgb_array(image: Image.Image) -> np.ndarray:
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    elif image.mode == "L":
        image = image.convert("RGB")
    return np.asarray(image)


def _join_rapid_txts(txts: Any) -> str:
    if not txts:
        return ""
    if isinstance(txts, str):
        return txts
    return "\n".join(str(t) for t in txts if t)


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
    rapidocr | rapidocr_onnxruntime | tesseract
    """
    preferred = (OCR_ENGINE or "auto").strip().lower()

    if preferred in {"tesseract", "tess"}:
        return _ocr_tesseract(image), "tesseract"

    if preferred in {"auto", "rapidocr", "rapid"}:
        rapid = _ocr_rapid(image)
        if rapid is not None:
            return rapid
        if preferred in {"rapidocr", "rapid"}:
            logger.warning("RapidOCR forced but failed; falling back to Tesseract")

    return _ocr_tesseract(image), "tesseract"


def reset_ocr_engines_for_tests() -> None:
    """Clear cached engines (unit tests only)."""
    global _rapid_engine, _rapid_failed, _legacy_engine, _legacy_failed
    with _lock:
        _rapid_engine = None
        _rapid_failed = False
        _legacy_engine = None
        _legacy_failed = False
