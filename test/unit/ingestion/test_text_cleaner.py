
from edi.modules.ingestion.infrastructure.processors.text_cleaner import (
    clean_text,
)


def test_clean_text_normalizes_whitespace():
    raw_text = (
        "SECTION  4:   EXCLUSIONS\n\n\n"
        "The Company   shall not be liable.\n"
        "1.  Loss or damage."
    )

    result = clean_text(raw_text)

    assert result == (
        "SECTION 4: EXCLUSIONS\n\n"
        "The Company shall not be liable.\n"
        "1. Loss or damage."
    )


def test_clean_text_removes_null_characters():
    raw_text = "Insurance\x00 policy"

    assert clean_text(raw_text) == "Insurance policy"


def test_clean_text_preserves_paragraphs():
    raw_text = "First paragraph.\n\nSecond paragraph."

    assert clean_text(raw_text) == raw_text


def test_clean_text_removes_excessive_blank_lines():
    raw_text = "First paragraph.\n\n\n\nSecond paragraph."

    assert clean_text(raw_text) == (
        "First paragraph.\n\nSecond paragraph."
    )
