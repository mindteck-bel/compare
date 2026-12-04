from app.extractors.ocr_postprocess import (
    join_line_end_hyphens,
    postprocess_ocr_text,
)


def test_join_line_end_hyphenation():
    raw = "This is an inter-\nnational agreement."
    assert "international" in join_line_end_hyphens(raw)
    assert "inter-\n" not in join_line_end_hyphens(raw)


def test_join_hyphen_with_spaces():
    raw = "co-\n operate"
    out = join_line_end_hyphens(raw)
    assert "cooperate" in out.replace(" ", "")


def test_postprocess_soft_hyphen():
    raw = "in\u00adternational"
    assert postprocess_ocr_text(raw) == "international"


def test_postprocess_space_before_comma():
    assert postprocess_ocr_text("Hello , world") == "Hello, world"


def test_postprocess_missing_space_after_period():
    out = postprocess_ocr_text("End.Start")
    assert out == "End. Start"


def test_false_hyphen_gap_lowercase():
    out = postprocess_ocr_text("inter- national")
    assert out == "international"
