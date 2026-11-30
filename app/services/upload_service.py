import hashlib
import io
import re
import zipfile
from pathlib import Path
from typing import BinaryIO

from app.core.config import settings
from app.core.exceptions import (
    BusinessRuleError,
    DuplicateResourceError,
    ResourceNotFoundError,
)
from app.repositories.document_repository import DocumentRepository
from app.repositories.document_version_repository import (
    DocumentVersionRepository,
)


class UploadRejectedError(BusinessRuleError):
    """Berkas ditolak sebelum disimpan; status_code mengikuti FR03."""

    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


class UploadService:
    """Menyimpan berkas unggahan sebagai versi dokumen baru.

    Batas keamanan (FR03):
    - ekstensi dibatasi dan isi berkas harus cocok dengan signature-nya;
    - ukuran dibatasi sebelum berkas ditulis ke disk;
    - nama berkas dari pengguna dibersihkan dan tidak pernah menentukan
      folder tujuan, sehingga path traversal tidak mungkin;
    - berkas identik (hash sama) untuk dokumen yang sama ditolak.
    """

    SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".docx", ".xlsx", ".png", ".jpg", ".jpeg"}
    IMAGE_SIGNATURES = {
        ".png": (b"\x89PNG\r\n\x1a\n",),
        ".jpg": (b"\xff\xd8\xff",),
        ".jpeg": (b"\xff\xd8\xff",),
    }

    # Bagian wajib di dalam arsip Office (keduanya berupa ZIP).
    OFFICE_MARKERS = {
        ".docx": "word/document.xml",
        ".xlsx": "xl/workbook.xml",
    }

    READ_BLOCK = 1024 * 1024

    def __init__(
        self,
        db,
        storage_root: Path | str | None = None,
        max_bytes: int | None = None,
    ):
        self.document_repository = DocumentRepository(db)
        self.version_repository = DocumentVersionRepository(db)
        self.storage_root = Path(
            storage_root or settings.source_storage_path
        ).resolve()
        self.max_bytes = (
            max_bytes
            if max_bytes is not None
            else settings.max_upload_size_mb * 1024 * 1024
        )

    def store_new_version(
        self,
        document_id: int,
        filename: str | None,
        stream: BinaryIO,
    ):
        if self.document_repository.get_by_id(document_id) is None:
            raise ResourceNotFoundError("Document not found.")

        extension = Path(filename or "").suffix.lower()

        if extension not in self.SUPPORTED_EXTENSIONS:
            raise UploadRejectedError(
                "Format berkas tidak didukung. "
                "Gunakan PDF, TXT, DOCX, XLSX, PNG, atau JPG.",
                status_code=415,
            )

        data = self._read_limited(stream)
        self._validate_content(extension, data)

        file_hash = hashlib.sha256(data).hexdigest()
        versions = self.version_repository.get_all(document_id)

        duplicate = next(
            (v for v in versions if v.file_hash == file_hash),
            None,
        )

        if duplicate is not None:
            raise DuplicateResourceError(
                "Berkas ini identik dengan versi "
                f"{duplicate.version_number} dokumen yang sama."
            )

        target = (
            self.storage_root
            / str(document_id)
            / f"{file_hash[:12]}_{self.safe_filename(filename, extension)}"
        )

        # Pengaman tambahan: tujuan wajib tetap di dalam storage_root.
        if self.storage_root not in target.resolve().parents:
            raise UploadRejectedError(
                "Nama berkas tidak valid.",
                status_code=422,
            )

        target.parent.mkdir(parents=True, exist_ok=True)
        written_here = not target.exists()

        if written_here:
            target.write_bytes(data)

        next_number = max(
            (v.version_number for v in versions),
            default=0,
        ) + 1

        try:
            return self.version_repository.create(
                document_id=document_id,
                version_number=next_number,
                file_path=str(target),
                file_hash=file_hash,
            )
        except Exception:
            if written_here:
                target.unlink(missing_ok=True)
            raise

    def _read_limited(self, stream: BinaryIO) -> bytes:
        buffer = bytearray()

        while True:
            block = stream.read(self.READ_BLOCK)

            if not block:
                break

            buffer.extend(block)

            if len(buffer) > self.max_bytes:
                limit_mb = self.max_bytes / (1024 * 1024)
                raise UploadRejectedError(
                    f"Berkas melebihi batas {limit_mb:g} MB.",
                    status_code=413,
                )

        if not buffer:
            raise UploadRejectedError(
                "Berkas kosong.",
                status_code=422,
            )

        return bytes(buffer)

    @classmethod
    def _validate_content(cls, extension: str, data: bytes) -> None:
        if extension == ".pdf":
            valid = data.startswith(b"%PDF-")
        elif extension in cls.IMAGE_SIGNATURES:
            valid = data.startswith(cls.IMAGE_SIGNATURES[extension])
        elif extension == ".txt":
            valid = cls._is_utf8_text(data)
        else:
            valid = cls._is_office_file(
                data,
                cls.OFFICE_MARKERS[extension],
            )

        if not valid:
            raise UploadRejectedError(
                f"Isi berkas tidak sesuai dengan format {extension}. "
                "Berkas mungkin rusak atau ekstensinya diganti.",
                status_code=422,
            )

    @staticmethod
    def _is_utf8_text(data: bytes) -> bool:
        if b"\x00" in data:
            return False

        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            return False

        return True

    @staticmethod
    def _is_office_file(data: bytes, marker: str) -> bool:
        if not data.startswith(b"PK\x03\x04"):
            return False

        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return marker in archive.namelist()
        except zipfile.BadZipFile:
            return False

    @staticmethod
    def safe_filename(filename: str | None, extension: str) -> str:
        # Ambil nama terakhir saja (buang folder, termasuk "..\" Windows).
        name = re.split(r"[\\/]", filename or "")[-1]
        stem = name[: -len(extension)] if name.lower().endswith(extension) else name
        stem = re.sub(r"[^\w.-]+", "_", stem).strip("._")[:80]

        return f"{stem or 'berkas'}{extension}"
