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
