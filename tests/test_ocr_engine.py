"""OCR engine path tests — LiteParse/OCRia and RapidOCR mocked for CI."""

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


def test_ocria_primary_path_mocked():
    fake_result = MagicMock()
    fake_result.text = "Building O1 receipt-\ninternational"

    fake_parser = MagicMock()
    fake_parser.parse.return_value = fake_result

    with (
        patch.object(ocr_engine, "_get_ocria_parser", return_value=fake_parser),
        patch.object(ocr_engine, "_ocr_rapid") as rapid,
        patch.object(ocr_engine, "OCR_ENGINE", "auto"),
        patch.object(ocr_engine, "OCRIA_ENABLED", True),
    ):
        text, engine = ocr_image(_blank_image())

    assert engine == "ocria-nano"
    assert "Building" in text
    # Post-process joins line-end hyphenation
    assert "international" in text
    assert "receipt-international" in text or "receiptinternational" in text
    fake_parser.parse.assert_called_once()
    rapid.assert_not_called()


def test_ocria_disabled_falls_to_rapid():
    fake_result = MagicMock()
    fake_result.txts = ("rapid only",)
    fake_engine = MagicMock(return_value=fake_result)

    with (
        patch.object(ocr_engine, "_get_ocria_parser") as ocria,
        patch.object(ocr_engine, "_get_rapid_engine", return_value=fake_engine),
        patch.object(ocr_engine, "_get_legacy_rapid_engine", return_value=None),
        patch.object(ocr_engine, "OCR_ENGINE", "auto"),
        patch.object(ocr_engine, "OCRIA_ENABLED", False),
    ):
        text, engine = ocr_image(_blank_image())

    assert engine == "rapidocr"
    assert "rapid" in text
    ocria.assert_not_called()


def test_ocria_missing_falls_to_rapid():
    fake_result = MagicMock()
    fake_result.txts = ("Building O1 receipt",)
    fake_engine = MagicMock(return_value=fake_result)

    with (
        patch.object(ocr_engine, "_get_ocria_parser", return_value=None),
        patch.object(ocr_engine, "_get_rapid_engine", return_value=fake_engine),
        patch.object(ocr_engine, "_get_legacy_rapid_engine", return_value=None),
        patch.object(ocr_engine, "OCR_ENGINE", "auto"),
        patch.object(ocr_engine, "OCRIA_ENABLED", True),
    ):
        text, engine = ocr_image(_blank_image())

    assert engine == "rapidocr"
    assert "Building" in text
    fake_engine.assert_called_once()


def test_rapidocr_primary_path_mocked():
    fake_result = MagicMock()
    fake_result.txts = ("Building O1 receipt",)

    fake_engine = MagicMock(return_value=fake_result)

    with (
        patch.object(ocr_engine, "_get_ocria_parser", return_value=None),
        patch.object(ocr_engine, "_get_rapid_engine", return_value=fake_engine),
        patch.object(ocr_engine, "_get_legacy_rapid_engine", return_value=None),
        patch.object(ocr_engine, "OCR_ENGINE", "rapidocr"),
        patch.object(ocr_engine, "OCRIA_ENABLED", True),
    ):
        text, engine = ocr_image(_blank_image())

    assert engine == "rapidocr"
    assert "Building" in text
    fake_engine.assert_called_once()


def test_tesseract_fallback_when_rapid_missing():
    with (
        patch.object(ocr_engine, "_get_ocria_parser", return_value=None),
        patch.object(ocr_engine, "_get_rapid_engine", return_value=None),
        patch.object(ocr_engine, "_get_legacy_rapid_engine", return_value=None),
        patch.object(ocr_engine, "_ocr_tesseract", return_value="fallback text") as tess,
        patch.object(ocr_engine, "OCR_ENGINE", "auto"),
        patch.object(ocr_engine, "OCRIA_ENABLED", True),
    ):
        text, engine = ocr_image(_blank_image())

    assert engine == "tesseract"
    assert text == "fallback text"
    tess.assert_called_once()


def test_forced_tesseract_skips_ocria_and_rapid():
    with (
        patch.object(ocr_engine, "_ocr_ocria") as ocria,
        patch.object(ocr_engine, "_ocr_rapid") as rapid,
        patch.object(ocr_engine, "_ocr_tesseract", return_value="tess only"),
        patch.object(ocr_engine, "OCR_ENGINE", "tesseract"),
    ):
        text, engine = ocr_image(_blank_image())

    assert engine == "tesseract"
    assert text == "tess only"
    ocria.assert_not_called()
    rapid.assert_not_called()


def test_legacy_rapidocr_path_mocked():
    legacy = MagicMock(return_value=([[None, "legacy line", 0.9]], 0.01))

    with (
        patch.object(ocr_engine, "_get_ocria_parser", return_value=None),
        patch.object(ocr_engine, "_get_rapid_engine", return_value=None),
        patch.object(ocr_engine, "_get_legacy_rapid_engine", return_value=legacy),
        patch.object(ocr_engine, "OCR_ENGINE", "auto"),
        patch.object(ocr_engine, "OCRIA_ENABLED", True),
    ):
        text, engine = ocr_image(_blank_image())

    assert engine == "rapidocr_onnxruntime"
    assert "legacy line" in text


def test_ocria_models_installed_helper():
    fake_pkg = MagicMock()
    fake_pkg.name = "ocria-nano"
    fake_pkg.complete = True

    complete = MagicMock()
    complete.list.return_value = [fake_pkg]
    with patch.dict("sys.modules", {"liteparse": MagicMock(models=complete)}):
        assert ocr_engine.ocria_models_installed("ocria-nano") is True

    empty = MagicMock()
    empty.list.return_value = []
    with patch.dict("sys.modules", {"liteparse": MagicMock(models=empty)}):
        assert ocr_engine.ocria_models_installed("ocria-nano") is False

    with patch.dict("sys.modules", {"liteparse": None}):
        # `from liteparse import models` fails → False
        assert ocr_engine.ocria_models_installed("ocria-nano") is False


def test_forced_ocria_falls_back_when_parse_fails():
    bad_parser = MagicMock()
    bad_parser.parse.side_effect = RuntimeError("ocr boom")

    fake_result = MagicMock()
    fake_result.txts = ("rapid after ocria",)
    fake_engine = MagicMock(return_value=fake_result)

    with (
        patch.object(ocr_engine, "_get_ocria_parser", return_value=bad_parser),
        patch.object(ocr_engine, "_get_rapid_engine", return_value=fake_engine),
        patch.object(ocr_engine, "_get_legacy_rapid_engine", return_value=None),
        patch.object(ocr_engine, "OCR_ENGINE", "ocria"),
        patch.object(ocr_engine, "OCRIA_ENABLED", True),
    ):
        text, engine = ocr_image(_blank_image())

    assert engine == "rapidocr"
    assert "rapid after ocria" in text
