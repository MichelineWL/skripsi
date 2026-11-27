"""Ekstraksi dan chunking DOCX (blok) serta XLSX (baris per sheet)."""

import hashlib
from datetime import datetime

import docx
import pytest
from openpyxl import Workbook

from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.organization import Organization
from app.services.chunking_service import ChunkDraft, ChunkingService
from app.services.extraction_service import ExtractionService


# --- DOCX -------------------------------------------------------------


def make_docx(path):
    document = docx.Document()
    document.add_heading("Alur Reimbursement", level=1)
    document.add_paragraph("Ajukan   bukti\npembayaran ke Finance.")
    document.add_paragraph("   ")

    table = document.add_table(rows=3, cols=2)
    table.cell(0, 0).text = "Tahap"
    table.cell(0, 1).text = "Tenggat"
    table.cell(1, 0).text = "Pengajuan"
    table.cell(1, 1).text = "H+3"
    table.cell(2, 0).text = "Pencairan"
    table.cell(2, 1).text = ""

    document.add_paragraph("Catatan akhir.")
    document.save(path)


def test_extract_docx_keeps_document_order_and_tables(tmp_path):
    path = tmp_path / "sop.docx"
    make_docx(path)

    content = ExtractionService._extract_docx(path)
    blocks = content.split(ExtractionService.BLOCK_SEPARATOR)

    assert blocks == [
        "# Alur Reimbursement",
        "Ajukan bukti pembayaran ke Finance.",
        "Tahap | Tenggat",
        "Tahap: Pengajuan | Tenggat: H+3",
        "Tahap: Pencairan",
        "Catatan akhir.",
    ]


def test_docx_merged_cells_are_not_duplicated(tmp_path):
    document = docx.Document()
    table = document.add_table(rows=2, cols=3)
    table.cell(0, 0).text = "A"
    table.cell(0, 1).text = "B"
    table.cell(0, 2).text = "C"
    merged = table.cell(1, 0).merge(table.cell(1, 1))
    merged.text = "gabung"
    table.cell(1, 2).text = "x"
    path = tmp_path / "merged.docx"
    document.save(path)

    blocks = ExtractionService._extract_docx(path).split(
        ExtractionService.BLOCK_SEPARATOR
    )

    assert blocks[-1] == "A: gabung | C: x"


def test_block_chunks_use_block_numbers():
    content = ExtractionService.BLOCK_SEPARATOR.join(
        ["# Judul", "Paragraf satu.", "Paragraf dua."]
    )

    drafts = ChunkingService._split_block_content(content)

    assert len(drafts) == 1
    assert (drafts[0].start, drafts[0].end) == (1, 3)
    assert drafts[0].content.startswith("# Judul")


# --- XLSX -------------------------------------------------------------


def make_xlsx(path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "General"
    sheet["A1"] = "To-do Finance"
    sheet.append([])
    sheet.append(["Tugas", "Selesai", "Tenggat", "Nominal"])
    sheet.append(["Rekap RAB", True, datetime(2026, 3, 1), 150000.0])
    sheet.append(["Cek invoice", False, None, 2.5])

    hidden = workbook.create_sheet("Hitungan")
    hidden["A1"] = "rahasia"
    hidden.sheet_state = "hidden"

    second = workbook.create_sheet("TWTW")
    second["B2"] = "Catatan tanpa header"

    workbook.create_sheet("Kosong")
    workbook.save(path)


def test_extract_xlsx_serializes_rows_with_column_names(tmp_path):
    path = tmp_path / "todo.xlsx"
    make_xlsx(path)

    content = ExtractionService._extract_xlsx(path)
    sections = content.split(ExtractionService.SHEET_SEPARATOR)

    assert sections == [
        "General\n"
        "1\tA: To-do Finance\n"
        "3\tTugas | Selesai | Tenggat | Nominal\n"
        "4\tTugas: Rekap RAB | Selesai: ya | "
        "Tenggat: 2026-03-01 | Nominal: 150000\n"
        "5\tTugas: Cek invoice | Selesai: tidak | Nominal: 2.5",
        "TWTW\n"
        "2\tB: Catatan tanpa header",
    ]


def test_xlsx_title_row_with_two_texts_is_not_header(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "RAB"
    sheet["B1"] = "RAB Main Event"
    sheet["C1"] = "COMPFEST"
    sheet.append(["No", "Item", "Qty", "Harga"])
    sheet.append([1, "Sewa venue", 1, 5000000])
    path = tmp_path / "rab.xlsx"
    workbook.save(path)

    content = ExtractionService._extract_xlsx(path)

    assert content == (
        "RAB\n"
        "1\tB: RAB Main Event | C: COMPFEST\n"
        "2\tNo | Item | Qty | Harga\n"
        "3\tNo: 1 | Item: Sewa venue | Qty: 1 | Harga: 5000000"
    )


def test_xlsx_without_text_header_uses_column_letters(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Angka"
    sheet.append([1, 2])
    sheet.append(["Total", 3])
    path = tmp_path / "angka.xlsx"
    workbook.save(path)

    assert ExtractionService._extract_xlsx(path) == (
        "Angka\n1\tA: 1 | B: 2\n2\tA: Total | B: 3"
    )


def test_sheet_chunks_keep_sheet_and_row_range(tmp_path):
    path = tmp_path / "todo.xlsx"
    make_xlsx(path)

    drafts = ChunkingService._split_sheet_content(
        ExtractionService._extract_xlsx(path)
    )

    assert [(d.scope, d.start, d.end) for d in drafts] == [
        ("General", 1, 5),
        ("TWTW", 2, 2),
    ]
    assert drafts[0].content.startswith("Sheet: General\nBaris 1: ")
    assert "Baris 4: Tugas: Rekap RAB" in drafts[0].content


def test_sheet_chunks_split_at_target_without_crossing_sheets():
    rows = "\n".join(
        f"{number}\tKolom: {'x' * 290}" for number in range(1, 31)
    )
    content = f"Data\n{rows}"

    drafts = ChunkingService._split_sheet_content(content)

    assert len(drafts) > 1
    assert all(
        len(d.content) <= ChunkingService.TARGET_CHUNK_SIZE
        for d in drafts
    )
    assert drafts[0].start == 1
    assert drafts[-1].end == 30
    # Rentang baris berurutan tanpa celah dan tanpa overlap.
    for previous, current in zip(drafts, drafts[1:]):
        assert current.start == previous.end + 1


def test_sheet_chunks_split_oversized_row():
    content = f"Data\n7\tCatatan: {'y' * 8000}"

    drafts = ChunkingService._split_sheet_content(content)

    assert len(drafts) > 1
    assert all((d.start, d.end) == (7, 7) for d in drafts)
    assert all(
        len(d.content) <= ChunkingService.MAX_CHUNK_SIZE
        for d in drafts
    )


def test_sheet_locator_includes_sheet_name():
    locator = ChunkingService._build_locator(
        9,
        0,
        ChunkDraft("x", 4, 12, scope="RAB Main"),
        units=("row", "rows"),
    )

    assert locator == "extracted_content:9:chunk:0:sheet:RAB Main:rows:4-12"


# --- Alur penuh lewat service ------------------------------------------


def create_version(db_session, path):
    organization = Organization(name="Org")
    db_session.add(organization)
    db_session.flush()
    document = Document(
        organization_id=organization.id,
        title="Doc",
        document_type="sop",
    )
    db_session.add(document)
    db_session.flush()
    version = DocumentVersion(
        document_id=document.id,
        version_number=1,
        file_path=str(path),
        file_hash=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    db_session.add(version)
    db_session.commit()
    return version


@pytest.mark.parametrize(
    ("filename", "maker", "method", "locator_suffix"),
    [
        ("sop.docx", make_docx, ExtractionService.DOCX_METHOD,
         ":blocks:1-6"),
        ("todo.xlsx", make_xlsx, ExtractionService.XLSX_METHOD,
         ":sheet:General:rows:1-5"),
    ],
)
def test_extract_and_chunk_office_files(
    db_session,
    tmp_path,
    filename,
    maker,
    method,
    locator_suffix,
):
    path = tmp_path / filename
    maker(path)
    version = create_version(db_session, path)

    extracted = ExtractionService(db_session).extract(version.id)
    chunks = ChunkingService(db_session).build_chunks(extracted.id)

    assert extracted.extraction_method == method
    assert chunks[0].page_number is None
    assert chunks[0].locator.endswith(locator_suffix)


def test_extract_empty_docx_is_rejected(db_session, tmp_path):
    from app.core.exceptions import BusinessRuleError

    path = tmp_path / "empty.docx"
    docx.Document().save(path)
    version = create_version(db_session, path)

    with pytest.raises(BusinessRuleError):
        ExtractionService(db_session).extract(version.id)
