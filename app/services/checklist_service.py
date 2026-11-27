from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.exceptions import (
    BusinessRuleError,
    DuplicateResourceError,
    ResourceNotFoundError,
)
from app.models.checklist_exclusion import ChecklistExclusion
from app.models.chunk import Chunk
from app.models.division import Division
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent, ReviewStatus
from app.models.period import Period
from app.models.program import Program
from app.repositories.source_repository import SourceRepository


class ChecklistStatus:
    FOUND = "found"
    NEEDS_REVIEW = "needs_review"
    MISSING = "missing"
    EXCLUDED = "excluded"


TYPE_LABELS = {"proposal": "Proposal", "sop": "SOP"}


def type_label(document_type: str) -> str:
    return TYPE_LABELS.get(document_type, document_type.replace("_", " ").capitalize())


def normalize_type(value: str | None) -> str:
    return (value or "").strip().lower()


class ChecklistService:
    """Checklist dokumen wajib per program (DR02, FR08).

    Status per (program, jenis dokumen):
    - found: ada dokumen yang teksnya sudah disetujui reviewer;
    - needs_review: dokumen ada, tetapi belum ada teks yang disetujui;
    - excluded: manusia menandai jenis ini tidak berlaku, dengan alasan;
    - missing: belum ditemukan di sistem. Ini BUKAN klaim bahwa dokumen
      tidak pernah dibuat; bisa jadi belum diunggah atau belum dilabeli.
    """

    def __init__(self, db, required_types: list[str] | None = None):
        self.db = db
        types = required_types if required_types is not None else settings.checklist_required_types
        # Unik, urutan dipertahankan.
        self.required_types = list(dict.fromkeys(normalize_type(t) for t in types if normalize_type(t)))

    def build(
        self,
        organization_id: int,
        period_id: int | None = None,
        division_id: int | None = None,
        program_id: int | None = None,
    ) -> dict:
        invalid = SourceRepository(self.db).find_invalid_context(
            organization_id=organization_id,
            period_id=period_id,
            division_id=division_id,
            program_id=program_id,
        )
        if invalid:
            raise BusinessRuleError(
                "Context filter not found in organization: " + ", ".join(invalid) + "."
            )

        programs = self._programs(organization_id, period_id, division_id, program_id)
        program_ids = [row.id for row in programs]
        documents = self._documents(organization_id, program_ids)
        exclusions = self._exclusions(program_ids)

        rows = []
        summary = {status: 0 for status in (
            ChecklistStatus.FOUND,
            ChecklistStatus.NEEDS_REVIEW,
            ChecklistStatus.MISSING,
            ChecklistStatus.EXCLUDED,
        )}

        for program in programs:
            items = []
            for document_type in self.required_types:
                docs = documents.get((program.id, document_type), [])
                exclusion = exclusions.get((program.id, document_type))
                status = self._status(docs, exclusion)
                summary[status] += 1
                items.append({
                    "document_type": document_type,
                    "label": type_label(document_type),
                    "status": status,
                    "documents": docs,
                    "exclusion": exclusion,
                })

            rows.append({
                "program_id": program.id,
                "program_name": program.name,
                "program_status": program.status,
                "period_id": program.period_id,
                "period_name": program.period_name,
                "division_id": program.division_id,
                "division_name": program.division_name,
                "items": items,
            })

        return {
            "required_types": [
                {"document_type": t, "label": type_label(t)}
                for t in self.required_types
            ],
            "programs": rows,
            "summary": summary,
            "unlabeled_documents": self._unlabeled(organization_id),
        }

    def add_exclusion(
        self,
        program_id: int,
        document_type: str,
        reason: str,
        excluded_by: str,
        organization_id: int | None = None,
    ) -> ChecklistExclusion:
        program = self.db.get(Program, program_id)
        if program is None or (
            organization_id is not None and program.organization_id != organization_id
        ):
            raise ResourceNotFoundError("Program not found.")

        document_type = normalize_type(document_type)
        if document_type not in self.required_types:
            raise BusinessRuleError("Jenis dokumen ini bukan bagian dari checklist.")

        reason = (reason or "").strip()
        excluded_by = (excluded_by or "").strip()
        if not reason:
            raise BusinessRuleError("Alasan wajib diisi.")
        if not excluded_by:
            raise BusinessRuleError("Nama pencatat wajib diisi.")

        exclusion = ChecklistExclusion(
            program_id=program_id,
            document_type=document_type,
            reason=reason,
            excluded_by=excluded_by[:100],
        )
        self.db.add(exclusion)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise DuplicateResourceError(
                "Jenis dokumen ini sudah ditandai tidak berlaku untuk program tersebut."
            ) from exc

        self.db.refresh(exclusion)
        return exclusion

    def remove_exclusion(self, exclusion_id: int, organization_id: int | None = None) -> None:
        exclusion = self.db.get(ChecklistExclusion, exclusion_id)
        program = self.db.get(Program, exclusion.program_id) if exclusion else None
        if exclusion is None or (
            organization_id is not None
            and (program is None or program.organization_id != organization_id)
        ):
            raise ResourceNotFoundError("Checklist exclusion not found.")

        self.db.delete(exclusion)
        self.db.commit()

    # ---------- internal ----------

    @staticmethod
    def _status(docs: list[dict], exclusion: dict | None) -> str:
        if any(doc["approved"] for doc in docs):
            return ChecklistStatus.FOUND
        if docs:
            return ChecklistStatus.NEEDS_REVIEW
        if exclusion is not None:
            return ChecklistStatus.EXCLUDED
        return ChecklistStatus.MISSING

    def _programs(self, organization_id, period_id, division_id, program_id):
        statement = (
            select(
                Program.id,
                Program.name,
                Program.status,
                Program.period_id,
                Program.division_id,
                Period.name.label("period_name"),
                Division.name.label("division_name"),
            )
            .join(Period, Period.id == Program.period_id)
            .join(Division, Division.id == Program.division_id)
            .where(Program.organization_id == organization_id)
            .order_by(Period.name.desc(), Division.name, Program.name, Program.id)
        )
        for column, value in (
            (Program.period_id, period_id),
            (Program.division_id, division_id),
            (Program.id, program_id),
        ):
            if value is not None:
                statement = statement.where(column == value)

        return list(self.db.execute(statement))

    def _document_flags(self):
        approved = exists().where(
            DocumentVersion.document_id == Document.id,
            ExtractedContent.document_version_id == DocumentVersion.id,
            ExtractedContent.review_status == ReviewStatus.APPROVED,
        )
        indexed = exists().where(
            DocumentVersion.document_id == Document.id,
            Chunk.document_version_id == DocumentVersion.id,
        )
        has_file = exists().where(DocumentVersion.document_id == Document.id)
        return approved.label("approved"), indexed.label("indexed"), has_file.label("has_file")

    def _documents(self, organization_id, program_ids) -> dict:
        if not program_ids or not self.required_types:
            return {}

        approved, indexed, has_file = self._document_flags()
        statement = (
            select(Document.id, Document.title, Document.document_type, Document.program_id, approved, indexed, has_file)
            .where(
                Document.organization_id == organization_id,
                Document.program_id.in_(program_ids),
                func.lower(func.trim(Document.document_type)).in_(self.required_types),
            )
            .order_by(Document.title, Document.id)
        )

        grouped = {}
        for row in self.db.execute(statement):
            key = (row.program_id, normalize_type(row.document_type))
            grouped.setdefault(key, []).append({
                "document_id": row.id,
                "title": row.title,
                "approved": bool(row.approved),
                "indexed": bool(row.indexed),
                "has_file": bool(row.has_file),
            })
        return grouped

    def _exclusions(self, program_ids) -> dict:
        if not program_ids:
            return {}

        rows = self.db.scalars(
            select(ChecklistExclusion).where(ChecklistExclusion.program_id.in_(program_ids))
        ).all()
        return {
            (row.program_id, row.document_type): {
                "id": row.id,
                "reason": row.reason,
                "excluded_by": row.excluded_by,
                "created_at": row.created_at,
            }
            for row in rows
        }

    def _unlabeled(self, organization_id) -> list[dict]:
        """Dokumen jenis wajib tanpa label program: kandidat isi checklist."""
        if not self.required_types:
            return []

        approved, indexed, has_file = self._document_flags()
        statement = (
            select(Document.id, Document.title, Document.document_type, approved, indexed, has_file)
            .where(
                Document.organization_id == organization_id,
                Document.program_id.is_(None),
                func.lower(func.trim(Document.document_type)).in_(self.required_types),
            )
            .order_by(Document.title, Document.id)
        )
        return [
            {
                "document_id": row.id,
                "title": row.title,
                "document_type": normalize_type(row.document_type),
                "approved": bool(row.approved),
                "indexed": bool(row.indexed),
                "has_file": bool(row.has_file),
            }
            for row in self.db.execute(statement)
        ]
