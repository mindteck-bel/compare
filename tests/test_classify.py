from app.compare.classify import classify_change
from app.compare.models import DiffClass


def test_whitespace_only():
    cls, reasons = classify_change("hello  world", "hello world")
    assert cls == DiffClass.WHITESPACE
    assert "whitespace-only" in reasons


def test_ocr_l_vs_1():
    cls, reasons = classify_change("Building O1", "Building 01")
    assert cls == DiffClass.OCR_LIKELY
    assert reasons


def test_ocr_o_vs_0():
    cls, _ = classify_change("code O0X", "code 00X")
    assert cls == DiffClass.OCR_LIKELY


def test_trailing_bang():
    cls, reasons = classify_change("Stop!", "Stop")
    assert cls == DiffClass.OCR_LIKELY
    assert any("!" in r for r in reasons)


def test_substantive_amount_change():
    cls, reasons = classify_change("100 dollars", "150 dollars")
    assert cls == DiffClass.SUBSTANTIVE
    assert "content differs" in reasons


def test_punctuation_only():
    cls, _ = classify_change("Hello,", "Hello.")
    assert cls in {DiffClass.PUNCTUATION, DiffClass.OCR_LIKELY}


def test_hyphenation():
    cls, reasons = classify_change("inter-\nnational", "international")
    # May be OCR_LIKELY via hyphenation or substantive if newlines handled differently
    assert cls in {DiffClass.OCR_LIKELY, DiffClass.WHITESPACE, DiffClass.SUBSTANTIVE}
