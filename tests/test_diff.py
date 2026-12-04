from app.compare.diff import compare_documents
from app.compare.models import DiffClass, ExtractedDocument


def _doc(name: str, text: str) -> ExtractedDocument:
    return ExtractedDocument(filename=name, format="txt", text=text)


def test_detects_substantive_and_ocr():
    left = _doc("a.txt", "Pay 100 dollars to Building O1!")
    right = _doc("b.txt", "Pay 150 dollars to Building 01")
    result = compare_documents(left, right)
    assert result.stats.total >= 2
    classes = {h.classification for h in result.hunks}
    assert DiffClass.SUBSTANTIVE in classes
    # O1 vs 01 and/or trailing ! should produce OCR-ish classification
    assert classes & {DiffClass.OCR_LIKELY, DiffClass.PUNCTUATION}


def test_identical_docs():
    left = _doc("a.txt", "Same text everywhere.")
    right = _doc("b.txt", "Same text everywhere.")
    result = compare_documents(left, right)
    assert result.stats.total == 0
    assert result.stats.similarity == 1.0


def test_filter_substantive():
    from app.compare.diff import filter_hunks

    left = _doc("a.txt", "Pay 100 to O1!")
    right = _doc("b.txt", "Pay 150 to 01")
    result = compare_documents(left, right)
    only = filter_hunks(result.hunks, "substantive")
    assert all(h.classification == DiffClass.SUBSTANTIVE for h in only)


def test_tiny_typo_surfaces_as_substantive():
    left = _doc("a.txt", "The contract amount is exact.")
    right = _doc("b.txt", "The contract amoubt is exact.")
    result = compare_documents(left, right)
    assert result.stats.total >= 1
    assert any(h.classification == DiffClass.SUBSTANTIVE for h in result.hunks)


def test_single_digit_change_not_buried():
    left = _doc("a.txt", "Invoice 100")
    right = _doc("b.txt", "Invoice 101")
    result = compare_documents(left, right)
    assert result.stats.substantive >= 1

