"""Chunking berhalaman untuk konten berformat "pypdf-paged"."""

import hashlib

import pytest

import app.services.extraction_service as extraction_module
from app.core.exceptions import BusinessRuleError
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent
from app.models.organization import Organization
from app.services.chunking_service import ChunkDraft, ChunkingService
from app.services.extraction_service import ExtractionService


PAGE = ExtractionService.PAGE_SEPARATOR


def paged(*pages):
    return PAGE.join(pages)


# --- Pemisahan halaman pada chunking ---


def test_single_page_has_page_one():
    drafts = ChunkingService._split_paged_content(
        "Isi halaman pertama."
    )

    assert drafts == [ChunkDraft("Isi halaman pertama.", 1, 1)]


def test_short_pages_merge_with_page_range():
    drafts = ChunkingService._split_paged_content(
        paged("Halaman satu.", "Halaman dua.")
    )

    assert len(drafts) == 1
    assert drafts[0].content == "Halaman satu.\n\nHalaman dua."
    assert (drafts[0].start, drafts[0].end) == (1, 2)


def test_numbering_survives_empty_pages():
    drafts = ChunkingService._split_paged_content(
        paged("", "  \n ", "Isi halaman tiga.")
    )

    assert len(drafts) == 1
    assert (drafts[0].start, drafts[0].end) == (3, 3)


def test_whitespace_is_normalized_within_each_page():
    drafts = ChunkingService._split_paged_content(
        paged("Kegiatan\n\nOpen\n\nTender", "COMPFEST\n\n16")
    )

    assert drafts[0].content == "Kegiatan Open Tender\n\nCOMPFEST 16"


def test_all_empty_pages_return_no_drafts():
    assert ChunkingService._split_paged_content(
        paged("", " ", "")
    ) == []


def test_overlap_extends_page_range_to_previous_page():
    page_one = "Kalimat halaman satu. " * 70
    page_two = "Kalimat halaman dua. " * 70
    page_three = "Kalimat halaman tiga. " * 70

    drafts = ChunkingService._split_paged_content(
        paged(page_one, page_two, page_three)
    )

    assert len(drafts) == 3
    assert (drafts[0].start, drafts[0].end) == (1, 1)

    # Overlap diambil dari akhir halaman sebelumnya.
    assert drafts[1].content.startswith("Kalimat halaman satu.")
    assert (drafts[1].start, drafts[1].end) == (1, 2)
    assert (drafts[2].start, drafts[2].end) == (2, 3)

    assert all(
        len(draft.content) <= ChunkingService.MAX_CHUNK_SIZE
        for draft in drafts
    )


def test_preamble_removal_keeps_original_page_numbers():
    content = paged(
        "Sampul",
        "Daftar isi PENDAHULUAN",
        "Lampiran nama",
        "PENDAHULUAN Isi pendahuluan.",
        "Bab berikutnya.",
    )

    drafts = ChunkingService._split_paged_content(
        content,
        remove_preamble=True,
    )

    assert len(drafts) == 1
    assert drafts[0].content.startswith("PENDAHULUAN Isi")
    assert "Sampul" not in drafts[0].content
    assert (drafts[0].start, drafts[0].end) == (4, 5)


def test_preamble_cut_mid_page_counts_that_page():
    content = paged(
        "PENDAHULUAN daftar isi",
        "Pengantar. PENDAHULUAN Isi.",
    )

    drafts = ChunkingService._split_paged_content(
        content,
        remove_preamble=True,
    )

    assert drafts[0].content == "PENDAHULUAN Isi."
    assert (drafts[0].start, drafts[0].end) == (2, 2)


def test_preamble_not_found_keeps_all_pages():
    drafts = ChunkingService._split_paged_content(
        paged("Satu.", "Dua."),
        remove_preamble=True,
    )

    assert (drafts[0].start, drafts[0].end) == (1, 2)


def test_locator_formats():
    assert ChunkingService._build_locator(
        3, 0, ChunkDraft("x")
    ) == "extracted_content:3:chunk:0"
    assert ChunkingService._build_locator(
        3, 1, ChunkDraft("x", 5, 5)
    ) == "extracted_content:3:chunk:1:page:5"
    assert ChunkingService._build_locator(
        3, 2, ChunkDraft("x", 5, 6)
    ) == "extracted_content:3:chunk:2:pages:5-6"


def test_split_units_without_pages_matches_split_content():
    text = "Sentence content is important. " * 1000

    drafts = ChunkingService._split_units([(text, None)])

    assert [d.content for d in drafts] == (
        ChunkingService._split_content(text)
    )
    assert all(d.start is None for d in drafts)


# --- build_chunks dengan database ---


def create_version(db_session, file_path="doc.pdf", file_hash="hash"):
    organization = Organization(name="Org")
    db_session.add(organization)
    db_session.flush()

    document = Document(
        organization_id=organization.id,
        title="Doc",
        document_type="proposal",
    )
    db_session.add(document)
    db_session.flush()

    version = DocumentVersion(
        document_id=document.id,
        version_number=1,
        file_path=file_path,
        file_hash=file_hash,
    )
    db_session.add(version)
    db_session.commit()

    return version


def create_extracted(db_session, method, content):
    version = create_version(db_session)

    extracted = ExtractedContent(
        document_version_id=version.id,
        extraction_method=method,
        content=content,
        extraction_status="completed",
    )
    db_session.add(extracted)
    db_session.commit()

    return extracted


def test_build_chunks_paged_sets_page_number_and_locator(db_session):
    extracted = create_extracted(
        db_session,
        ExtractionService.PAGED_PDF_METHOD,
        paged("", "Isi halaman dua."),
    )

    chunks = ChunkingService(db_session).build_chunks(extracted.id)

    assert len(chunks) == 1
    assert chunks[0].page_number == 2
    assert chunks[0].locator == (
        f"extracted_content:{extracted.id}:chunk:0:page:2"
    )


def test_build_chunks_legacy_pypdf_has_no_page(db_session):
    extracted = create_extracted(
        db_session,
        "pypdf",
        "Halaman satu.\n\nHalaman dua.",
    )

    chunks = ChunkingService(db_session).build_chunks(extracted.id)

    assert len(chunks) == 1
    assert chunks[0].page_number is None
    assert chunks[0].locator == (
        f"extracted_content:{extracted.id}:chunk:0"
    )


def test_build_chunks_paged_empty_raises(db_session):
    extracted = create_extracted(
        db_session,
        ExtractionService.PAGED_PDF_METHOD,
        paged(" ", ""),
    )

    with pytest.raises(BusinessRuleError):
        ChunkingService(db_session).build_chunks(extracted.id)


# --- Ekstraksi PDF berhalaman ---


class FakePage:
    def __init__(self, text):
        self._text = text

    def extract_text(self):
        return self._text


def fake_reader(page_texts):
    class FakeReader:
        def __init__(self, path):
            self.pages = [FakePage(text) for text in page_texts]

    return FakeReader


def test_extract_pdf_separates_pages_with_form_feed(monkeypatch):
    monkeypatch.setattr(
        extraction_module,
        "PdfReader",
        fake_reader(["Halaman\nsatu", None, "Halaman  tiga"]),
    )

    result = ExtractionService._extract_pdf("dummy.pdf")

    assert result.split(PAGE) == [
        "Halaman satu",
        "",
        "Halaman tiga",
    ]


def test_extract_keeps_leading_empty_page(
    monkeypatch,
    db_session,
    tmp_path,
):
    monkeypatch.setattr(
        extraction_module,
        "PdfReader",
        fake_reader(["", "Isi halaman dua"]),
    )

    pdf_path = tmp_path / "doc.pdf"
    pdf_path.write_bytes(b"%PDF-fake")

    version = create_version(
        db_session,
        file_path=str(pdf_path),
        file_hash=hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
    )

    extracted = ExtractionService(db_session).extract(version.id)

    assert extracted.extraction_method == (
        ExtractionService.PAGED_PDF_METHOD
    )
    assert extracted.content == PAGE + "Isi halaman dua"


def test_extract_rejects_pdf_with_only_empty_pages(
    monkeypatch,
    db_session,
    tmp_path,
):
    monkeypatch.setattr(
        extraction_module,
        "PdfReader",
        fake_reader(["", None]),
    )

    pdf_path = tmp_path / "empty.pdf"
    pdf_path.write_bytes(b"%PDF-empty")

    version = create_version(
        db_session,
        file_path=str(pdf_path),
        file_hash=hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
    )

    with pytest.raises(BusinessRuleError):
        ExtractionService(db_session).extract(version.id)


def test_ocr_pages_keep_their_lines_so_tables_stay_readable():
    page = "JUDUL\nWaktu | Menu | Porsi\nSabtu pagi  |  Snack box | 440\n\nKeputusan: 1"

    drafts = ChunkingService._split_paged_content(paged(page), keep_lines=True)

    assert drafts[0].content == "JUDUL\nWaktu | Menu | Porsi\nSabtu pagi | Snack box | 440\nKeputusan: 1"
