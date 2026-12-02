"""Daftar file ala penyimpanan awan (halaman Dokumen).

Satu baris per dokumen, memakai versi terbarunya: nama file asli, ukuran,
tanggal unggah, jumlah versi, dan status apakah isinya sudah bisa dipakai
chatbot.
"""

import re
from pathlib import Path

from sqlalchemy import func, select

from app.core.exceptions import ResourceNotFoundError
from app.models.chunk import Chunk
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent, ReviewStatus
from app.core.file_store import is_remote, store_for
from app.services.title_service import is_generic_title


class FileStatus:
    READY = "ready"                # disetujui dan terindeks: bisa ditanyakan
    NOT_INDEXED = "not_indexed"    # disetujui, belum dimasukkan ke pencarian
    NEEDS_REVIEW = "needs_review"  # menunggu pemeriksaan peneliti
    REJECTED = "rejected"          # teks ditolak peneliti
    FAILED = "failed"              # teks gagal dibaca
    NO_FILE = "no_file"            # dokumen tanpa berkas


# Berkas unggahan disimpan sebagai "<12 hex hash>_<nama asli>".
_STORED_PREFIX = re.compile(r"^[0-9a-f]{12}_")


def display_name(file_path: str) -> str:
    name = Path(file_path.replace("\\", "/")).name
    return _STORED_PREFIX.sub("", name)


class LibraryService:
    def __init__(self, db):
        self.db = db

    def list_files(self, organization_id: int) -> list[dict]:
        documents = self.db.scalars(
            select(Document)
            .where(Document.organization_id == organization_id)
            .order_by(Document.title, Document.id)
        ).all()
        if not documents:
            return []

        doc_ids = [doc.id for doc in documents]
        versions = self.db.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id.in_(doc_ids))
            .order_by(DocumentVersion.document_id, DocumentVersion.version_number)
        ).all()

        by_doc: dict[int, list[DocumentVersion]] = {}
        for version in versions:
            by_doc.setdefault(version.document_id, []).append(version)

        latest_ids = [items[-1].id for items in by_doc.values()]
        contents = self._latest_contents(latest_ids)
        indexed = self._indexed_versions(latest_ids)

        rows = []
        for doc in documents:
            items = by_doc.get(doc.id, [])
            latest = items[-1] if items else None
            rows.append({
                "document_id": doc.id,
                "title": doc.title,
                "document_type": doc.document_type,
                "folder_id": doc.folder_id,
                "generic_title": is_generic_title(doc.title),
                "version_count": len(items),
                "latest_version": self._version_view(latest) if latest else None,
                "versions": [self._version_view(v) for v in reversed(items)],
                "status": self._status(latest, contents, indexed),
            })
        return rows

    def stored_file(self, document_id: int, version_id: int | None = None) -> tuple[str, str]:
        """Lokasi berkas (path lokal atau supabase://...) dan nama tampilannya."""
        statement = select(DocumentVersion).where(DocumentVersion.document_id == document_id)
        if version_id is not None:
            statement = statement.where(DocumentVersion.id == version_id)
        else:
            statement = statement.order_by(DocumentVersion.version_number.desc()).limit(1)

        version = self.db.scalars(statement).first()
        if version is None:
            raise ResourceNotFoundError("Berkas tidak ditemukan.")
        return version.file_path, display_name(version.file_path)

    def file_for_version(self, document_id: int, version_id: int | None = None) -> tuple[Path, str]:
        """Path lokal yang bisa dibaca (berkas Supabase diunduh ke folder sementara)."""
        stored, name = self.stored_file(document_id, version_id)
        return store_for(stored).local_path(stored), name

    # ---------- internal ----------

    @staticmethod
    def _version_view(version: DocumentVersion) -> dict:
        name = display_name(version.file_path)
        size = version.file_size
        if size is None and not is_remote(version.file_path):
            path = Path(version.file_path)
            size = path.stat().st_size if path.is_file() else None
        return {
            "id": version.id,
            "version_number": version.version_number,
            "file_name": name,
            "extension": Path(name).suffix.lower().lstrip("."),
            "size_bytes": size,
            "uploaded_at": version.uploaded_at,
        }

    def _latest_contents(self, version_ids) -> dict[int, ExtractedContent]:
        if not version_ids:
            return {}
        newest = (
            select(func.max(ExtractedContent.id))
            .where(ExtractedContent.document_version_id.in_(version_ids))
            .group_by(ExtractedContent.document_version_id)
        )
        rows = self.db.scalars(select(ExtractedContent).where(ExtractedContent.id.in_(newest))).all()
        return {row.document_version_id: row for row in rows}

    def _indexed_versions(self, version_ids) -> set[int]:
        if not version_ids:
            return set()
        return set(self.db.scalars(
            select(Chunk.document_version_id).where(Chunk.document_version_id.in_(version_ids)).distinct()
        ).all())

    @staticmethod
    def _status(latest, contents, indexed) -> str:
        if latest is None:
            return FileStatus.NO_FILE
        content = contents.get(latest.id)
        if content is None or content.extraction_status != "completed":
            return FileStatus.FAILED
        if content.review_status == ReviewStatus.REJECTED:
            return FileStatus.REJECTED
        if content.review_status != ReviewStatus.APPROVED:
            return FileStatus.NEEDS_REVIEW
        return FileStatus.READY if latest.id in indexed else FileStatus.NOT_INDEXED
