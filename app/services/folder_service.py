"""Folder dokumen satu tingkat (halaman Dokumen).

Folder dipakai untuk merapikan dokumen dan, bila dipilih, membatasi
pencarian chatbot. Dokumen boleh tanpa folder.
"""

from sqlalchemy import func, select, update

from app.core.exceptions import BusinessRuleError, ResourceNotFoundError
from app.models.document import Document
from app.models.folder import Folder
from app.models.organization import Organization


MAX_NAME = 100


def clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not name:
        raise BusinessRuleError("Nama folder tidak boleh kosong.")
    if len(name) > MAX_NAME:
        raise BusinessRuleError(f"Nama folder paling panjang {MAX_NAME} karakter.")
    return name


class FolderService:
    def __init__(self, db):
        self.db = db

    def list(self, organization_id: int) -> list[dict]:
        self._organization(organization_id)
        counts = dict(
            self.db.execute(
                select(Document.folder_id, func.count(Document.id))
                .where(Document.organization_id == organization_id, Document.folder_id.is_not(None))
                .group_by(Document.folder_id)
            ).all()
        )
        folders = self.db.scalars(
            select(Folder)
            .where(Folder.organization_id == organization_id)
            .order_by(func.lower(Folder.name), Folder.id)
        ).all()
        return [self._view(folder, counts.get(folder.id, 0)) for folder in folders]

    def create(self, organization_id: int, name: str) -> dict:
        self._organization(organization_id)
        name = clean_name(name)
        self._ensure_unique(organization_id, name)
        folder = Folder(organization_id=organization_id, name=name)
        self.db.add(folder)
        self.db.commit()
        self.db.refresh(folder)
        return self._view(folder, 0)

    def rename(self, folder_id: int, name: str) -> dict:
        folder = self.get(folder_id)
        name = clean_name(name)
        self._ensure_unique(folder.organization_id, name, exclude_id=folder.id)
        folder.name = name
        self.db.commit()
        self.db.refresh(folder)
        return self._view(folder, self._count(folder.id))

    def delete(self, folder_id: int) -> int:
        """Hapus folder; dokumennya menjadi tanpa folder. Mengembalikan jumlahnya."""
        folder = self.get(folder_id)
        moved = self._count(folder.id)
        # Diisi eksplisit: SQLite tidak menjalankan ON DELETE SET NULL tanpa PRAGMA.
        self.db.execute(update(Document).where(Document.folder_id == folder.id).values(folder_id=None))
        self.db.delete(folder)
        self.db.commit()
        return moved

    def move_document(self, document_id: int, folder_id: int | None) -> Document:
        document = self.db.get(Document, document_id)
        if document is None:
            raise ResourceNotFoundError("Dokumen tidak ditemukan.")
        if folder_id is not None:
            self.validate(document.organization_id, folder_id)
        document.folder_id = folder_id
        self.db.commit()
        self.db.refresh(document)
        return document

    def get(self, folder_id: int) -> Folder:
        folder = self.db.get(Folder, folder_id)
        if folder is None:
            raise ResourceNotFoundError("Folder tidak ditemukan.")
        return folder

    def validate(self, organization_id: int, folder_id: int) -> Folder:
        folder = self.db.get(Folder, folder_id)
        if folder is None or folder.organization_id != organization_id:
            raise BusinessRuleError("Folder tidak ditemukan di organisasi ini.")
        return folder

    # ---------- internal ----------

    def _organization(self, organization_id: int) -> None:
        if self.db.get(Organization, organization_id) is None:
            raise ResourceNotFoundError("Organisasi tidak ditemukan.")

    def _ensure_unique(self, organization_id: int, name: str, exclude_id: int | None = None) -> None:
        statement = select(Folder.id).where(
            Folder.organization_id == organization_id,
            func.lower(Folder.name) == name.lower(),
        )
        if exclude_id is not None:
            statement = statement.where(Folder.id != exclude_id)
        if self.db.scalar(statement) is not None:
            raise BusinessRuleError(f"Folder \"{name}\" sudah ada.")

    def _count(self, folder_id: int) -> int:
        return self.db.scalar(select(func.count(Document.id)).where(Document.folder_id == folder_id)) or 0

    @staticmethod
    def _view(folder: Folder, document_count: int) -> dict:
        return {
            "id": folder.id,
            "organization_id": folder.organization_id,
            "name": folder.name,
            "document_count": document_count,
        }
