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
    assert reasons


def test_tiny_digit_change_is_substantive():
    cls, reasons = classify_change("100", "101")
    assert cls == DiffClass.SUBSTANTIVE
    assert "tiny content change" in reasons or "content differs" in reasons


def test_tiny_typo_is_substantive():
    cls, reasons = classify_change("cat", "car")
    assert cls == DiffClass.SUBSTANTIVE


def test_punctuation_only():
    cls, _ = classify_change("Hello,", "Hello.")
    assert cls in {DiffClass.PUNCTUATION, DiffClass.OCR_LIKELY}


def test_comma_period_ocr_swap():
    cls, reasons = classify_change(",", ".")
    assert cls == DiffClass.OCR_LIKELY
    assert any("punctuation" in r.lower() or "OCR" in r for r in reasons)


def test_comma_vs_period_on_stem():
    cls, reasons = classify_change("total,00", "total.00")
    assert cls == DiffClass.OCR_LIKELY
    assert reasons


def test_hyphenation_line_break():
    cls, reasons = classify_change("inter-\nnational", "international")
    assert cls == DiffClass.OCR_LIKELY
    assert any("hyphen" in r.lower() for r in reasons)


def test_missing_hyphen_merge():
    cls, reasons = classify_change("well-known", "wellknown")
    assert cls == DiffClass.OCR_LIKELY
    assert any("hyphen" in r.lower() or "merge" in r.lower() for r in reasons)


def test_hyphen_vs_spaced_words():
    cls, reasons = classify_change("well-known", "well known")
    assert cls == DiffClass.OCR_LIKELY
    assert any("hyphen" in r.lower() or "merge" in r.lower() for r in reasons)


def test_space_merge_without_hyphen():
    cls, reasons = classify_change("well known", "wellknown")
    assert cls == DiffClass.OCR_LIKELY
