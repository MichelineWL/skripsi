
import hashlib
import re
from datetime import date, datetime, time
from pathlib import Path

from pypdf import PdfReader

from app.repositories.document_version_repository import (
    DocumentVersionRepository,
)
from app.repositories.extracted_content_repository import (
    ExtractedContentRepository,
)

from app.core.config import settings
from app.core.exceptions import (
    BusinessRuleError,
    ResourceNotFoundError,
)
from app.services.ocr_service import IMAGE_MIME_TYPES, OcrService


class ExtractionService:
    SUPPORTED_EXTENSIONS = {".txt", ".pdf", ".docx", ".xlsx", *IMAGE_MIME_TYPES}

    # Teks PDF disimpan per halaman dengan pemisah form feed
    # (konvensi pdftotext) agar nomor halaman dapat dipulihkan
    # saat chunking. Nama metode menandai format ini sehingga
    # konten lama ("pypdf", tanpa pemisah) tetap dapat dibedakan.
    PAGE_SEPARATOR = "\f"
    PAGED_PDF_METHOD = "pypdf-paged"

    # Gambar dan halaman PDF tanpa lapisan teks (hasil foto/scan) dibaca
    # dengan OCR Gemini. Formatnya sama dengan PDF berhalaman.
    OCR_METHOD = OcrService.METHOD
    PAGED_METHODS = (PAGED_PDF_METHOD, OCR_METHOD)
    # Halaman dengan teks lebih pendek dari ini dianggap gambar.
    MIN_PAGE_CHARS = 20

    # DOCX: satu blok per paragraf atau baris tabel (urutan dokumen),
    # dipisahkan baris kosong; heading diberi awalan "#".
    BLOCK_SEPARATOR = "\n\n"
    DOCX_METHOD = "python-docx-blocks"

    # XLSX: satu bagian per sheet (dipisahkan form feed). Baris pertama
    # bagian adalah nama sheet; baris berikutnya "<nomor baris>\t<isi>".
    SHEET_SEPARATOR = "\f"
    ROW_NUMBER_SEPARATOR = "\t"
    XLSX_METHOD = "openpyxl-rows"

    def __init__(self, db, ocr_service=None):
        self.db = db
        self._ocr = ocr_service
        self.extracted_content_repository = (
            ExtractedContentRepository(db)
        )
        self.document_version_repository = (
            DocumentVersionRepository(db)
        )

    def extract(self, document_version_id: int):
        version = self.document_version_repository.get_by_id(
            document_version_id
        )

        if version is None:
            raise ResourceNotFoundError(
                "Document version not found."
            )

        from app.core.file_store import is_remote, store_for

        file_path = Path(version.file_path)

        try:
            if is_remote(version.file_path):
                # Supabase Storage: unduh ke folder sementara lalu baca seperti biasa.
                try:
                    file_path = store_for(version.file_path).local_path(version.file_path)
                except ResourceNotFoundError as exc:
                    raise BusinessRuleError("Source file does not exist.") from exc

            if not file_path.exists():
                raise BusinessRuleError(
                    "Source file does not exist."
                )

            if not file_path.is_file():
                raise BusinessRuleError(
                    "Source path is not a file."
                )

            extension = file_path.suffix.lower()

            if extension not in self.SUPPORTED_EXTENSIONS:
                raise BusinessRuleError(
                    "Unsupported file format. "
                    "Only PDF, TXT, DOCX, XLSX, PNG, and JPG are supported."
                )

            actual_hash = self._calculate_hash(file_path)

            if actual_hash != version.file_hash:
                raise BusinessRuleError(
                    "Source file hash does not match "
                    "the registered document version."
                )

            self.document_version_repository.update_processing_status(
                document_version_id=document_version_id,
                processing_status="processing",
            )

            if extension == ".txt":
                content = self._extract_txt(file_path)
                extraction_method = "utf-8"
            elif extension == ".docx":
                content = self._extract_docx(file_path)
                extraction_method = self.DOCX_METHOD
            elif extension == ".xlsx":
                content = self._extract_xlsx(file_path)
                extraction_method = self.XLSX_METHOD
            elif extension in IMAGE_MIME_TYPES:
                content = self._ocr_pages(file_path, IMAGE_MIME_TYPES[extension], [""])
                extraction_method = self.OCR_METHOD
            else:
                content = self._extract_pdf(file_path)
                extraction_method = self.PAGED_PDF_METHOD
                pages = content.split(self.PAGE_SEPARATOR)
                if self._ocr_available() and any(
                    len(page.strip()) < self.MIN_PAGE_CHARS for page in pages
                ):
                    try:
                        content = self._ocr_pages(file_path, "application/pdf", pages)
                        extraction_method = self.OCR_METHOD
                    except BusinessRuleError:
                        # Tanpa OCR, halaman bergambar tetap kosong dan
                        # diberi peringatan pada pemeriksaan.
                        if not content.strip():
                            raise

            # Pemisah halaman di awal/akhir tidak boleh ikut
            # dibuang karena menentukan nomor halaman.
            if extraction_method != self.PAGED_PDF_METHOD:
                content = content.strip()

            if not content.strip():
                raise BusinessRuleError(
                    "No text content could be extracted."
                )

            extracted_content = (
                self.extracted_content_repository.create(
                    document_version_id=document_version_id,
                    extraction_method=extraction_method,
                    content=content,
                    extraction_status="completed",
                )
            )

            self.document_version_repository.update_processing_status(
                document_version_id=document_version_id,
                processing_status="completed",
            )

            return extracted_content

        except BusinessRuleError:
            self.document_version_repository.update_processing_status(
                document_version_id=document_version_id,
                processing_status="failed",
            )
            raise

        except Exception as exc:
            self.document_version_repository.update_processing_status(
                document_version_id=document_version_id,
                processing_status="failed",
            )

            raise BusinessRuleError(
                "Document extraction failed."
            ) from exc

    def _ocr_available(self) -> bool:
        return self._ocr is not None or settings.ocr_enabled

    @property
    def ocr(self):
        if self._ocr is None:
            self._ocr = OcrService()
        return self._ocr

    def _ocr_pages(self, file_path: Path, mime_type: str, pages: list[str]) -> str:
        """Mengisi halaman tanpa teks dengan hasil OCR; halaman yang sudah
        memiliki lapisan teks tetap memakai teks aslinya."""
        if not self._ocr_available():
            raise BusinessRuleError("OCR tidak diaktifkan di server.")
        read = self.ocr.read(file_path.read_bytes(), mime_type, page_count=len(pages))
        merged = [
            self._normalize_ocr_text(ocr) if len(page.strip()) < self.MIN_PAGE_CHARS else page
            for page, ocr in zip(pages, read)
        ]
        return self.PAGE_SEPARATOR.join(merged)

    @staticmethod
    def _normalize_ocr_text(text: str) -> str:
        # Baris dipertahankan (tabel, daftar), spasi berlebih dirapikan.
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.replace("\f", " ").splitlines()]
        return "\n".join(line for line in lines if line)

    @staticmethod
    def _calculate_hash(file_path: Path) -> str:
        sha256 = hashlib.sha256()

        with file_path.open("rb") as file:
            for block in iter(
                lambda: file.read(4096),
                b"",
            ):
                sha256.update(block)

        return sha256.hexdigest()

    @staticmethod
    def _extract_txt(file_path: Path) -> str:
        return file_path.read_text(
            encoding="utf-8"
        )

    @classmethod
    def _normalize_pdf_page_text(
        cls,
        page_text: str,
    ) -> str:
        if not page_text:
            return ""

        # Menggabungkan elemen teks yang terpisah
        # oleh newline atau whitespace dari layout PDF.
        normalized = re.sub(
            r"\s+",
            " ",
            page_text,
        )

        return normalized.strip()

    @classmethod
    def _extract_pdf(cls, file_path: Path) -> str:
        reader = PdfReader(str(file_path))

        page_texts = []

        for page in reader.pages:
            raw_text = page.extract_text() or ""

            normalized_text = (
                cls._normalize_pdf_page_text(raw_text)
            )

            # Halaman kosong tetap disimpan agar urutan
            # nomor halaman tidak bergeser.
            page_texts.append(normalized_text)

        return cls.PAGE_SEPARATOR.join(page_texts)

    # --- DOCX ---------------------------------------------------------

    @staticmethod
    def _clean_text(value) -> str:
        return re.sub(r"\s+", " ", str(value)).strip()

    @classmethod
    def _docx_heading_level(cls, paragraph) -> int:
        style_name = (
            paragraph.style.name if paragraph.style is not None else ""
        ) or ""

        if style_name == "Title":
            return 1

        match = re.match(r"Heading (\d+)$", style_name)

        return int(match.group(1)) if match else 0

    @classmethod
    def _docx_table_blocks(cls, table) -> list[str]:
        rows = []

        for row in table.rows:
            cells = []
            seen = set()

            # Sel gabungan (merged) muncul berulang; ambil sekali,
            # tetapi tetap isi posisinya agar label kolom selaras.
            for cell in row.cells:
                if id(cell._tc) in seen:
                    cells.append("")
                    continue

                seen.add(id(cell._tc))
                cells.append(cls._clean_text(cell.text))

            if any(cells):
                rows.append(cells)

        if not rows:
            return []

        if len(rows) == 1:
            return [" | ".join(c for c in rows[0] if c)]

        header = rows[0]
        blocks = [" | ".join(c for c in header if c)]

        for cells in rows[1:]:
            parts = []

            for index, value in enumerate(cells):
                if not value:
                    continue

                label = header[index] if index < len(header) else ""

                parts.append(
                    f"{label}: {value}"
                    if label and label != value
                    else value
                )

            blocks.append(" | ".join(parts))

        return blocks

    @classmethod
    def _extract_docx(cls, file_path: Path) -> str:
        import docx
        from docx.table import Table

        document = docx.Document(str(file_path))
        blocks = []

        for item in document.iter_inner_content():
            if isinstance(item, Table):
                blocks.extend(cls._docx_table_blocks(item))
                continue

            text = cls._clean_text(item.text)

            if not text:
                continue

            level = cls._docx_heading_level(item)

            blocks.append(
                f"{'#' * level} {text}" if level else text
            )

        return cls.BLOCK_SEPARATOR.join(blocks)

    # --- XLSX ---------------------------------------------------------

    @classmethod
    def _format_cell(cls, value) -> str:
        if value is None:
            return ""

        if isinstance(value, bool):
            return "ya" if value else "tidak"

        if isinstance(value, datetime):
            if value.time() == time(0, 0):
                return value.date().isoformat()

            return value.isoformat(sep=" ")

        if isinstance(value, (date, time)):
            return value.isoformat()

        if isinstance(value, float) and value.is_integer():
            return str(int(value))

        return cls._clean_text(value)

    HEADER_SEARCH_ROWS = 10

    @classmethod
    def _find_header_index(cls, rows: list) -> int | None:
        """Pilih baris header di antara beberapa baris berisi pertama.

        Header = baris yang seluruh sel terisinya teks, minimal dua sel,
        dengan jumlah sel terisi terbanyak (baris judul biasanya hanya
        berisi satu atau dua sel). Mengembalikan None bila tidak ada.
        """
        best_index = None
        best_count = 1

        for index, (_, raw_values, values) in enumerate(
            rows[:cls.HEADER_SEARCH_ROWS]
        ):
            non_empty = [
                raw for raw, text in zip(raw_values, values) if text
            ]

            if not all(isinstance(raw, str) for raw in non_empty):
                continue

            if len(non_empty) > best_count:
                best_index = index
                best_count = len(non_empty)

        return best_index

    @classmethod
    def _extract_xlsx(cls, file_path: Path) -> str:
        from openpyxl import load_workbook
        from openpyxl.utils import get_column_letter

        # data_only: nilai hasil rumus yang tersimpan pada berkas.
        workbook = load_workbook(
            str(file_path),
            data_only=True,
        )

        sections = []

        try:
            for sheet in workbook.worksheets:
                if sheet.sheet_state != "visible":
                    continue

                rows = []

                for row in sheet.iter_rows():
                    raw_values = [cell.value for cell in row]
                    values = [
                        cls._format_cell(value)
                        for value in raw_values
                    ]

                    if any(values):
                        rows.append((row[0].row, raw_values, values))

                header_index = cls._find_header_index(rows)
                header = (
                    rows[header_index][2]
                    if header_index is not None
                    else None
                )

                lines = []

                for index, (number, _, values) in enumerate(rows):
                    prefix = f"{number}{cls.ROW_NUMBER_SEPARATOR}"

                    if index == header_index:
                        lines.append(
                            prefix + " | ".join(v for v in values if v)
                        )
                        continue

                    # Baris sebelum header (judul) memakai huruf kolom.
                    use_header = (
                        header_index is not None
                        and index > header_index
                    )

                    parts = []

                    for column, value in enumerate(values):
                        if not value:
                            continue

                        label = (
                            header[column]
                            if use_header
                            and column < len(header)
                            and header[column]
                            else get_column_letter(column + 1)
                        )

                        parts.append(f"{label}: {value}")

                    lines.append(prefix + " | ".join(parts))

                if lines:
                    sheet_name = cls._clean_text(sheet.title)
                    sections.append(
                        "\n".join([sheet_name, *lines])
                    )
        finally:
            workbook.close()

        return cls.SHEET_SEPARATOR.join(sections)
