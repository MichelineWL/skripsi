
from app.services.extraction_service import ExtractionService


def test_normalize_pdf_page_text_joins_fragmented_words():
    raw_text = (
        "Menjadi\n"
        "wadah\n"
        "bagi\n"
        "masyarakat\n"
        "untuk\n"
        "mengembangkan"
    )

    result = (
        ExtractionService._normalize_pdf_page_text(
            raw_text
        )
    )

    assert result == (
        "Menjadi wadah bagi masyarakat untuk mengembangkan"
    )


def test_normalize_pdf_page_text_collapses_whitespace():
    raw_text = "  COMPFEST   16 \n\n  2024  "

    result = (
        ExtractionService._normalize_pdf_page_text(
            raw_text
        )
    )

    assert result == "COMPFEST 16 2024"


def test_normalize_pdf_page_text_handles_empty_input():
    assert (
        ExtractionService._normalize_pdf_page_text("")
        == ""
    )


def test_normalize_pdf_page_text_preserves_word_order():
    raw_text = (
        "Teknologi\n"
        "informasi\n"
        "melalui\n"
        "COMPFEST"
    )

    result = (
        ExtractionService._normalize_pdf_page_text(
            raw_text
        )
    )

    assert result == (
        "Teknologi informasi melalui COMPFEST"
    )
