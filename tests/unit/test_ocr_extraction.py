import hashlib
import json

import pytest

import app.services.extraction_service as extraction_module
from app.core.exceptions import BusinessRuleError
from app.services.chunking_service import ChunkingService
from app.services.extraction_service import ExtractionService
from app.services.ocr_service import OcrService
from app.services.review_service import ReviewService
from tests.unit.test_paged_chunking import create_version, fake_reader

PAGE = ExtractionService.PAGE_SEPARATOR
TEXT_PAGE = "Halaman ini sudah memiliki lapisan teks yang cukup panjang."


class FakeGenerator:
    def __init__(self, pages=None, error=None):
        self.pages = pages
        self.error = error
        self.calls = []
        self.last_model = "gemini-test"

    def generate(self, contents):
        self.calls.append(contents)
        if self.error:
            raise self.error
        return json.dumps({"pages": self.pages})


def make_file(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    return path


def version_for(db_session, path):
    return create_version(
        db_session,
        file_path=str(path),
        file_hash=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


def test_photo_pdf_pages_are_read_with_ocr(monkeypatch, db_session, tmp_path):
    monkeypatch.setattr(extraction_module, "PdfReader", fake_reader(["", TEXT_PAGE, None]))
    path = make_file(tmp_path, "foto.pdf", b"%PDF-foto")
    generator = FakeGenerator(["Rundown  FKD\n\nNo | Acara", "abaikan", "Penutup"])

    extracted = ExtractionService(db_session, OcrService(generator)).extract(
        version_for(db_session, path).id
    )

    assert extracted.extraction_method == ExtractionService.OCR_METHOD
    # Halaman berteks tetap memakai teks asli; halaman gambar diisi OCR.
    assert extracted.content.split(PAGE) == ["Rundown FKD\nNo | Acara", TEXT_PAGE, "Penutup"]
    assert len(generator.calls) == 1


def test_text_pdf_does_not_call_ocr(monkeypatch, db_session, tmp_path):
    monkeypatch.setattr(extraction_module, "PdfReader", fake_reader([TEXT_PAGE]))
    path = make_file(tmp_path, "teks.pdf", b"%PDF-teks")
    generator = FakeGenerator(["x"])

    extracted = ExtractionService(db_session, OcrService(generator)).extract(
        version_for(db_session, path).id
    )

    assert extracted.extraction_method == ExtractionService.PAGED_PDF_METHOD
    assert generator.calls == []


def test_image_is_read_as_one_page(db_session, tmp_path):
    path = make_file(tmp_path, "notulen.jpg", b"\xff\xd8\xff-foto")
    generator = FakeGenerator(["Notulensi rapat 12 Maret"])

    extracted = ExtractionService(db_session, OcrService(generator)).extract(
        version_for(db_session, path).id
    )

    assert extracted.extraction_method == ExtractionService.OCR_METHOD
    assert extracted.content == "Notulensi rapat 12 Maret"


def test_ocr_failure_keeps_text_pages(monkeypatch, db_session, tmp_path):
    monkeypatch.setattr(extraction_module, "PdfReader", fake_reader(["", TEXT_PAGE]))
    path = make_file(tmp_path, "campur.pdf", b"%PDF-campur")
    generator = FakeGenerator(error=BusinessRuleError("Model AI sedang sibuk."))

    extracted = ExtractionService(db_session, OcrService(generator)).extract(
        version_for(db_session, path).id
    )

    assert extracted.extraction_method == ExtractionService.PAGED_PDF_METHOD
    assert extracted.content == PAGE + TEXT_PAGE


def test_ocr_page_count_mismatch_is_rejected(db_session, tmp_path):
    path = make_file(tmp_path, "foto.png", b"\x89PNG\r\n\x1a\n-foto")
    generator = FakeGenerator(["satu", "dua"])

    with pytest.raises(BusinessRuleError):
        ExtractionService(db_session, OcrService(generator)).extract(
            version_for(db_session, path).id
        )


def test_ocr_content_is_chunked_with_page_locators(db_session, tmp_path):
    path = make_file(tmp_path, "foto.png", b"\x89PNG\r\n\x1a\n-foto")
    extracted = ExtractionService(db_session, OcrService(FakeGenerator(["Isi foto halaman"]))).extract(
        version_for(db_session, path).id
    )

    chunks = ChunkingService(db_session).build_chunks(extracted.id)

    assert chunks[0].page_number == 1
    assert "page" in chunks[0].locator


def test_ocr_content_gets_review_warning():
    warnings = ReviewService.quality_warnings(
        ExtractionService.OCR_METHOD, "Nama [tidak terbaca]" + PAGE + "isi"
    )
    assert any("OCR" in w for w in warnings)
    assert any("1 bagian" in w for w in warnings)


def test_ocr_disabled_without_explicit_service(monkeypatch, db_session, tmp_path):
    monkeypatch.setattr(extraction_module, "PdfReader", fake_reader([""]))
    path = make_file(tmp_path, "kosong.pdf", b"%PDF-kosong")

    with pytest.raises(BusinessRuleError):
        ExtractionService(db_session).extract(version_for(db_session, path).id)
