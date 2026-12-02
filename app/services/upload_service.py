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
        # Supabase Storage dipakai jika dikonfigurasi (deploy); folder
        # tujuan yang diberikan eksplisit (tes) selalu lokal.
        from app.core.file_store import LocalFileStore, get_file_store

        self.file_store = LocalFileStore(self.storage_root) if storage_root else get_file_store()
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
        self.check_extension(filename)
        return self.store_bytes(document_id, filename, self._read_limited(stream))

    def check_extension(self, filename: str | None) -> str:
        extension = Path(filename or "").suffix.lower()

        if extension not in self.SUPPORTED_EXTENSIONS:
            raise UploadRejectedError(
                "Format berkas tidak didukung. "
                "Gunakan PDF, TXT, DOCX, XLSX, PNG, atau JPG.",
                status_code=415,
            )
        return extension

    def check_size(self, size: int) -> None:
        if size > self.max_bytes:
            raise UploadRejectedError(
                f"Berkas melebihi batas {self.max_bytes / (1024 * 1024):g} MB.",
                status_code=413,
            )
        if size <= 0:
            raise UploadRejectedError("Berkas kosong.", status_code=422)

    INCOMING_PREFIX = "incoming/"

    def direct_upload_ticket(self, document_id: int, filename: str, size: int) -> dict:
        if self.document_repository.get_by_id(document_id) is None:
            raise ResourceNotFoundError("Document not found.")
        extension = self.check_extension(filename)
        self.check_size(size)
        if not self.file_store.remote:
            return {"direct": False}
        import uuid

        key = f"{self.INCOMING_PREFIX}{document_id}/{uuid.uuid4().hex}{extension}"
        return {
            "direct": True,
            "upload_url": self.file_store.signed_upload_url(key),
            "upload_key": key,
        }

    def complete_direct_upload(self, document_id: int, filename: str, upload_key: str):
        """Membaca berkas yang sudah diunggah browser ke folder incoming/,
        memeriksanya seperti unggahan biasa, lalu menyimpannya sebagai versi."""
        prefix = f"{self.INCOMING_PREFIX}{document_id}/"
        if (
            not self.file_store.remote
            or not upload_key.startswith(prefix)
            or ".." in upload_key
            or "/" in upload_key[len(prefix):]
        ):
            raise UploadRejectedError("Unggahan tidak dikenali. Coba unggah ulang.", status_code=400)

        incoming = self.file_store.stored_path(upload_key)
        try:
            data = self.file_store.read_bytes(incoming)
        except ResourceNotFoundError as exc:
            raise UploadRejectedError("Berkas belum sampai di penyimpanan. Coba unggah ulang.", status_code=400) from exc
        try:
            return self.store_bytes(document_id, filename, data)
        finally:
            # Salinan sementara selalu dihapus, berhasil atau ditolak.
            try:
                self.file_store.delete(incoming)
            except Exception:
                pass

    def store_bytes(self, document_id: int, filename: str | None, data: bytes):
        """Memvalidasi isi berkas lalu menyimpannya sebagai versi baru."""
        if self.document_repository.get_by_id(document_id) is None:
            raise ResourceNotFoundError("Document not found.")
        extension = self.check_extension(filename)
        self.check_size(len(data))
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

        key = f"{document_id}/{file_hash[:12]}_{self.safe_filename(filename, extension)}"
        stored_path, written_here = self._save(key, data, extension)

        next_number = max(
            (v.version_number for v in versions),
            default=0,
        ) + 1

        try:
            return self.version_repository.create(
                document_id=document_id,
                version_number=next_number,
                file_path=stored_path,
                file_hash=file_hash,
                file_size=len(data),
            )
        except Exception:
            if written_here:
                try:
                    self.file_store.delete(stored_path)
                except Exception:
                    pass
            raise

    CONTENT_TYPES = {
        ".pdf": "application/pdf",
        ".txt": "text/plain",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
    }

    def _save(self, key: str, data: bytes, extension: str) -> tuple[str, bool]:
        if not self.file_store.remote:
            target = (self.storage_root / key).resolve()
            # Pengaman tambahan: tujuan wajib tetap di dalam storage_root.
            if self.storage_root not in target.parents:
                raise UploadRejectedError("Nama berkas tidak valid.", status_code=422)
            written_here = not target.exists()
            return self.file_store.save(key, data), written_here
        return self.file_store.save(key, data, self.CONTENT_TYPES.get(extension)), True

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
