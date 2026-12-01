"""Ruang kerja UAT terpisah per peserta.

Setiap peserta UAT mendapat salinan organisasi korpus FKD (templat) sendiri,
sehingga unggahan, versi baru, dan hasil pemeriksaan seorang peserta tidak
terlihat oleh peserta lain. Salinan dibuat sekali saat peserta pertama kali
masuk ke prototipe, lalu dipakai lagi pada kunjungan berikutnya.

Vektor di Qdrant ikut disalin dari templat (bukan dihitung ulang), sehingga
pembuatan ruang kerja tidak memanggil layanan embedding.
"""

import threading
from uuid import uuid4

from qdrant_client.models import PointStruct

from app.core.config import settings
from app.core.exceptions import BusinessRuleError
from app.models.checklist_exclusion import ChecklistExclusion
from app.models.folder import Folder
from app.models.chunk import Chunk
from app.models.division import Division
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent
from app.models.extraction_review import ExtractionReview
from app.models.organization import Organization
from app.models.period import Period
from app.models.program import Program
from app.services.qdrant_service import QdrantService, _shared_lock

_create_lock = threading.Lock()


def workspace_name(template_name: str, participant_code: str) -> str:
    return f"{template_name} - {participant_code}"


class UatWorkspaceService:
    def __init__(self, db, qdrant_service=None, template_name: str | None = None):
        self.db = db
        self._qdrant = qdrant_service
        self.template_name = template_name or settings.uat_template_organization

    @property
    def qdrant(self):
        if self._qdrant is None:
            self._qdrant = QdrantService()
        return self._qdrant

    def template(self) -> Organization:
        template = (
            self.db.query(Organization)
            .filter(Organization.name == self.template_name)
            .order_by(Organization.id)
            .first()
        )
        if template is None:
            raise BusinessRuleError("Korpus UAT belum disiapkan di server.")
        return template

    def ensure(self, participant_code: str) -> dict:
        """Mengembalikan ruang kerja peserta; dibuat dari templat bila belum ada."""
        template = self.template()
        name = workspace_name(template.name, participant_code)
        with _create_lock:
            existing = self.db.query(Organization).filter(Organization.name == name).first()
            if existing is not None:
                return {"organization_id": existing.id, "created": False}
            organization_id = self._clone(template, name)
        return {"organization_id": organization_id, "created": True}

    # ------------------------------------------------------------------

    def _copy(self, obj, **overrides):
        columns = type(obj).__mapper__.column_attrs
        data = {c.key: getattr(obj, c.key) for c in columns if c.key != "id"}
        data.update(overrides)
        new = type(obj)(**data)
        self.db.add(new)
        self.db.flush()
        return new

    def _clone(self, template: Organization, name: str) -> int:
        db = self.db
        new_points = []
        try:
            org = self._copy(template, name=name)

            periods = {}
            for item in db.query(Period).filter(Period.organization_id == template.id):
                periods[item.id] = self._copy(item, organization_id=org.id).id

            divisions = {}
            for item in db.query(Division).filter(Division.organization_id == template.id):
                divisions[item.id] = self._copy(
                    item, organization_id=org.id, period_id=periods[item.period_id]
                ).id

            programs = {}
            for item in db.query(Program).filter(Program.organization_id == template.id):
                programs[item.id] = self._copy(
                    item,
                    organization_id=org.id,
                    period_id=periods[item.period_id],
                    division_id=divisions[item.division_id],
                ).id

            if programs:
                for item in db.query(ChecklistExclusion).filter(
                    ChecklistExclusion.program_id.in_(list(programs))
                ):
                    self._copy(item, program_id=programs[item.program_id])

            folders = {}
            for item in db.query(Folder).filter(Folder.organization_id == template.id):
                folders[item.id] = self._copy(item, organization_id=org.id).id

            documents = {}
            for item in db.query(Document).filter(Document.organization_id == template.id):
                documents[item.id] = self._copy(
                    item,
                    organization_id=org.id,
                    period_id=periods.get(item.period_id),
                    division_id=divisions.get(item.division_id),
                    program_id=programs.get(item.program_id),
                    folder_id=folders.get(item.folder_id),
                ).id

            versions = {}
            if documents:
                for item in db.query(DocumentVersion).filter(
                    DocumentVersion.document_id.in_(list(documents))
                ):
                    # Berkas asli tidak pernah diubah, jadi jalurnya boleh dipakai bersama.
                    versions[item.id] = self._copy(item, document_id=documents[item.document_id]).id

            contents = {}
            if versions:
                for item in db.query(ExtractedContent).filter(
                    ExtractedContent.document_version_id.in_(list(versions))
                ):
                    contents[item.id] = self._copy(
                        item, document_version_id=versions[item.document_version_id]
                    ).id

            if contents:
                for item in db.query(ExtractionReview).filter(
                    ExtractionReview.extracted_content_id.in_(list(contents))
                ):
                    self._copy(item, extracted_content_id=contents[item.extracted_content_id])

                template_chunks = (
                    db.query(Chunk).filter(Chunk.extracted_content_id.in_(list(contents))).all()
                )
                vectors = self._template_vectors(
                    [c.vector_id for c in template_chunks if c.vector_id]
                )
                for item in template_chunks:
                    new_content = contents[item.extracted_content_id]
                    new_version = versions[item.document_version_id]
                    new_vector_id = None
                    point = vectors.get(item.vector_id) if item.vector_id else None
                    if point is not None:
                        new_vector_id = str(uuid4())
                        payload = dict(point.payload or {})
                        payload.update(
                            organization_id=org.id,
                            extracted_content_id=new_content,
                            document_version_id=new_version,
                        )
                        new_points.append(
                            PointStruct(id=new_vector_id, vector=point.vector, payload=payload)
                        )
                    self._copy(
                        item,
                        extracted_content_id=new_content,
                        document_version_id=new_version,
                        vector_id=new_vector_id,
                    )

            if new_points:
                with _shared_lock:
                    self.qdrant.client.upsert(
                        collection_name=self.qdrant.collection_name,
                        points=new_points,
                        wait=True,
                    )
            db.commit()
            return org.id
        except Exception as exc:
            db.rollback()
            if new_points:
                try:
                    self.qdrant.delete_vectors([str(p.id) for p in new_points])
                except Exception:
                    pass
            if isinstance(exc, BusinessRuleError):
                raise
            raise BusinessRuleError("Ruang kerja peserta belum berhasil disiapkan.") from exc

    def _template_vectors(self, vector_ids: list[str]) -> dict:
        if not vector_ids:
            return {}
        with _shared_lock:
            points = self.qdrant.client.retrieve(
                collection_name=self.qdrant.collection_name,
                ids=vector_ids,
                with_vectors=True,
                with_payload=True,
            )
        return {str(p.id): p for p in points}
