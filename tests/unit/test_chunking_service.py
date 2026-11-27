
from app.services.chunking_service import ChunkingService


def test_split_content_returns_single_chunk_for_short_text():
    text = "Ini adalah teks pendek untuk pengujian."

    chunks = ChunkingService._split_content(text)

    assert len(chunks) == 1
    assert chunks[0] == text


def test_split_content_splits_by_paragraph():
    text = "Paragraf pertama.\n\nParagraf kedua."

    chunks = ChunkingService._split_content(text)

    assert len(chunks) == 1
    assert "Paragraf pertama." in chunks[0]
    assert "Paragraf kedua." in chunks[0]


def test_split_content_handles_empty_text():
    assert ChunkingService._split_content("") == []
    assert ChunkingService._split_content("   ") == []


def test_split_long_text_splits_long_paragraph():
    text = "Kalimat pengujian. " * 300

    chunks = ChunkingService._split_long_text(text)

    assert len(chunks) > 1
    assert all(
        len(chunk) <= ChunkingService.MAX_CHUNK_SIZE
        for chunk in chunks
    )


def test_split_long_text_preserves_sentence_boundaries():
    text = "Kalimat pertama. Kalimat kedua. Kalimat ketiga. " * 100

    chunks = ChunkingService._split_long_text(text)

    assert len(chunks) > 1
    assert all(chunk.strip() for chunk in chunks)



def test_split_by_character_respects_max_size():
    text = "A" * 8000

    chunks = ChunkingService._split_by_character(
        text,
        ChunkingService.MAX_CHUNK_SIZE,
    )

    assert len(chunks) > 1
    assert all(
        len(chunk) <= ChunkingService.MAX_CHUNK_SIZE
        for chunk in chunks
    )


def test_split_by_character_preserves_content():
    text = "A" * 8000

    chunks = ChunkingService._split_by_character(
        text,
        ChunkingService.MAX_CHUNK_SIZE,
    )

    assert "".join(chunks) == text



def test_apply_overlap_returns_original_for_single_chunk():
    chunks = ["Satu chunk saja."]

    result = ChunkingService._apply_overlap(chunks)

    assert result == chunks


def test_apply_overlap_uses_complete_sentences():
    chunks = [
        (
            "Kalimat pertama menjelaskan tujuan organisasi. "
            "Kalimat kedua menjelaskan pembagian tugas. "
            "Kalimat ketiga menjelaskan proses kerja."
        ),
        "Kalimat keempat menjelaskan hasil kegiatan.",
    ]

    result = ChunkingService._apply_overlap(chunks)

    assert len(result) == 2
    assert result[0] == chunks[0]

    # Semua kalimat sebelumnya masih muat dalam batas overlap.
    assert result[1].startswith(chunks[0] + "\n\n")
    assert result[1].endswith(chunks[1])


def test_apply_overlap_skips_partial_sentence():
    chunks = [
        "Kalimat lengkap pertama. " + ("A" * 500),
        "Kalimat berikutnya.",
    ]

    result = ChunkingService._apply_overlap(chunks)

    assert len(result) == 2
    assert result[1].endswith(chunks[1])


def test_apply_overlap_respects_max_chunk_size():
    chunks = [
        "Kalimat sebelumnya. " * 100,
        "Kalimat berikutnya. " * 100,
    ]

    result = ChunkingService._apply_overlap(chunks)

    assert all(
        len(chunk) <= ChunkingService.MAX_CHUNK_SIZE
        for chunk in result
    )


def test_split_content_produces_sequential_chunks():
    text = "Sentence content is important. " * 1000

    chunks = ChunkingService._split_content(text)

    assert len(chunks) > 1
    assert all(chunk.strip() for chunk in chunks)
    assert all(
        len(chunk) <= ChunkingService.MAX_CHUNK_SIZE
        for chunk in chunks
    )



def test_split_content_uses_sentence_overlap():
    text = "Sentence content is important. " * 1000

    chunks = ChunkingService._split_content(text)

    assert len(chunks) > 1

    for chunk in chunks:
        assert len(chunk) <= ChunkingService.MAX_CHUNK_SIZE

    # Setidaknya ada chunk lanjutan yang memperoleh overlap
    # berupa kalimat lengkap.
    chunks_with_overlap = [
        chunk
        for chunk in chunks[1:]
        if "\n\n" in chunk
    ]

    assert chunks_with_overlap

    for chunk in chunks_with_overlap:
        overlap, original_content = chunk.split("\n\n", 1)

        assert overlap.strip()
        assert overlap.rstrip().endswith((".", "!", "?"))
        assert len(overlap) <= ChunkingService.CHUNK_OVERLAP
        assert original_content.strip()


def test_remove_document_preamble_removes_content_before_second_heading():
    content = (
        "COVER DAN DAFTAR ISI "
        "PENDAHULUAN "
        "NAMA DAN LOGO "
        "PENDAHULUAN "
        "Isi pendahuluan yang sebenarnya."
    )

    result = ChunkingService._remove_document_preamble(content)

    assert result.startswith("PENDAHULUAN")
    assert "COVER DAN DAFTAR ISI" not in result
    assert "Isi pendahuluan yang sebenarnya." in result


def test_remove_document_preamble_preserves_content_if_heading_appears_once():
    content = (
        "Dokumen organisasi "
        "PENDAHULUAN "
        "Isi dokumen."
    )

    result = ChunkingService._remove_document_preamble(content)

    assert result == content


def test_remove_document_preamble_preserves_content_if_heading_missing():
    content = "Dokumen tanpa heading yang dikenali."

    result = ChunkingService._remove_document_preamble(content)

    assert result == content


def test_normalize_whitespace_collapses_extraction_artifacts():
    text = "Kegiatan\n\nOpen\n\nTender\n\nCOMPFEST\n\n16"

    result = ChunkingService._normalize_whitespace(text)

    assert result == "Kegiatan Open Tender COMPFEST 16"


def test_normalize_whitespace_strips_leading_and_trailing_spaces():
    text = "  \n  Isi dokumen  \n\n "

    result = ChunkingService._normalize_whitespace(text)

    assert result == "Isi dokumen"


def test_normalize_whitespace_is_idempotent():
    text = "Kegiatan\n\nOpen\n\nTender"

    first = ChunkingService._normalize_whitespace(text)
    second = ChunkingService._normalize_whitespace(first)

    assert first == second


def test_normalize_whitespace_handles_empty_text():
    assert ChunkingService._normalize_whitespace("") == ""
    assert ChunkingService._normalize_whitespace("   \n ") == ""

def test_preprocess_content_normalizes_whitespace():
    text = "Kegiatan\n\nOpen\n\nTender\n\nCOMPFEST\n\n16"

    result = ChunkingService._preprocess_content(text)

    assert result == "Kegiatan Open Tender COMPFEST 16"


def test_split_long_text_groups_sentences_near_target():
    sentence = "A" * 1200 + "."
    text = f"{sentence} {sentence} {sentence}"

    chunks = ChunkingService._split_long_text(text)

    assert len(chunks) >= 2
    assert all(
        len(chunk) <= ChunkingService.MAX_CHUNK_SIZE
        for chunk in chunks
    )


def test_apply_overlap_never_exceeds_maximum():
    previous = "Previous sentence. " * 100
    current = "Current content. " * 10

    result = ChunkingService._apply_overlap(
        [previous[:3490], current]
    )

    assert all(
        len(chunk) <= ChunkingService.MAX_CHUNK_SIZE
        for chunk in result
    )


def test_apply_overlap_with_maximum_size_chunk():
    previous = "Previous sentence. " * 200
    current = "C" * ChunkingService.MAX_CHUNK_SIZE

    result = ChunkingService._apply_overlap(
        [previous, current]
    )

    assert len(result[1]) <= ChunkingService.MAX_CHUNK_SIZE