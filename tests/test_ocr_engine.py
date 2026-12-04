"""OCR engine path tests — RapidOCR mocked for CI reliability."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from app.extractors import ocr_engine
from app.extractors.ocr_engine import ocr_image, reset_ocr_engines_for_tests


@pytest.fixture(autouse=True)
def _reset_engines():
    reset_ocr_engines_for_tests()
    yield
    reset_ocr_engines_for_tests()


def _blank_image():
    return Image.new("RGB", (64, 32), color=(255, 255, 255))


def test_rapidocr_primary_path_mocked():
    fake_result = MagicMock()
    fake_result.txts = ("Building O1 receipt",)

    fake_engine = MagicMock(return_value=fake_result)

    with (
        patch.object(ocr_engine, "_get_rapid_engine", return_value=fake_engine),
        patch.object(ocr_engine, "_get_legacy_rapid_engine", return_value=None),
        patch.dict("os.environ", {"COMPARE_OCR_ENGINE": "auto"}),
    ):
        # Re-read config used at call time via module attribute
        with patch.object(ocr_engine, "OCR_ENGINE", "auto"):
            text, engine = ocr_image(_blank_image())

    assert engine == "rapidocr"
    assert "Building" in text
    fake_engine.assert_called_once()


def test_tesseract_fallback_when_rapid_missing():
    with (
        patch.object(ocr_engine, "_get_rapid_engine", return_value=None),
        patch.object(ocr_engine, "_get_legacy_rapid_engine", return_value=None),
        patch.object(ocr_engine, "_ocr_tesseract", return_value="fallback text") as tess,
        patch.object(ocr_engine, "OCR_ENGINE", "auto"),
    ):
        text, engine = ocr_image(_blank_image())

    assert engine == "tesseract"
    assert text == "fallback text"
    tess.assert_called_once()


def test_forced_tesseract_skips_rapid():
    with (
        patch.object(ocr_engine, "_ocr_rapid") as rapid,
        patch.object(ocr_engine, "_ocr_tesseract", return_value="tess only"),
        patch.object(ocr_engine, "OCR_ENGINE", "tesseract"),
    ):
        text, engine = ocr_image(_blank_image())

    assert engine == "tesseract"
    assert text == "tess only"
    rapid.assert_not_called()


def test_legacy_rapidocr_path_mocked():
    legacy = MagicMock(return_value=([[None, "legacy line", 0.9]], 0.01))

    with (
        patch.object(ocr_engine, "_get_rapid_engine", return_value=None),
        patch.object(ocr_engine, "_get_legacy_rapid_engine", return_value=legacy),
        patch.object(ocr_engine, "OCR_ENGINE", "auto"),
    ):
        text, engine = ocr_image(_blank_image())

    assert engine == "rapidocr_onnxruntime"
    assert "legacy line" in text
