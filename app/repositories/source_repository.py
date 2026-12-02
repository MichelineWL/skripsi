from collections.abc import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.division import Division
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.extracted_content import ExtractedContent, ReviewStatus
from app.models.folder import Folder
from app.models.period import Period
from app.models.program import Program


class SourceRepository:
    """Metadata sumber (dokumen, versi, konteks) untuk hasil retrieval.

    Metadata dibaca dari database saat query agar selalu mutakhir
    dan tidak bergantung pada payload vektor yang dapat basi.
    """

    def __init__(self, db: Session):
        self.db = db

    def find_invalid_context(
        self,
        organization_id: int,
        period_id: int | None = None,
        division_id: int | None = None,
        program_id: int | None = None,
        folder_id: int | None = None,
    ) -> list[str]:
        """Nama filter yang tidak ada pada organisasi tersebut."""
        invalid = []

        for name, model, value in (
            ("period_id", Period, period_id),
            ("division_id", Division, division_id),
            ("program_id", Program, program_id),
            ("folder_id", Folder, folder_id),
        ):
            if value is None:
                continue

            exists = self.db.scalar(
                select(model.id).where(
                    model.id == value,
                    model.organization_id == organization_id,
                )
            )

            if exists is None:
                invalid.append(name)

        return invalid

    def get_version_ids(
        self,
        organization_id: int,
        period_id: int | None = None,
        division_id: int | None = None,
        program_id: int | None = None,
        latest_versions_only: bool = False,
        folder_id: int | None = None,
    ) -> list[int]:
        """ID versi dokumen yang sesuai konteks (untuk pre-filter)."""
        statement = (
            select(DocumentVersion.id)
            .join(
                Document,
                Document.id == DocumentVersion.document_id,
            )
            .where(Document.organization_id == organization_id)
        )

        for column, value in (
            (Document.period_id, period_id),
            (Document.division_id, division_id),
            (Document.program_id, program_id),
            (Document.folder_id, folder_id),
        ):
            if value is not None:
                statement = statement.where(column == value)

        if latest_versions_only:
            latest_versions = (
                select(
                    DocumentVersion.document_id,
                    func.max(DocumentVersion.version_number).label(
                        "latest_version_number"
                    ),
                )
                .group_by(DocumentVersion.document_id)
                .subquery()
            )

            statement = statement.join(
                latest_versions,
                (latest_versions.c.document_id == Document.id)
                & (
                    latest_versions.c.latest_version_number
                    == DocumentVersion.version_number
                ),
            )

        return list(
            self.db.scalars(
                statement.order_by(DocumentVersion.id)
            ).all()
        )

    def latest_versions_by_title(
        self, organization_id: int, allowed_version_ids: Iterable[int] | None = None
    ) -> tuple[dict[int, str], dict[int, int]]:
        """Judul tiap dokumen organisasi dan id versi terbarunya
        (dibatasi ke allowed_version_ids jika diberikan)."""
        latest = (
            select(DocumentVersion.document_id, func.max(DocumentVersion.version_number).label("number"))
            .group_by(DocumentVersion.document_id)
            .subquery()
        )
        statement = (
            select(Document.id, Document.title, DocumentVersion.id)
            .join(DocumentVersion, DocumentVersion.document_id == Document.id)
            .join(latest, (latest.c.document_id == Document.id) & (latest.c.number == DocumentVersion.version_number))
            .where(Document.organization_id == organization_id)
        )
        allowed = set(allowed_version_ids) if allowed_version_ids is not None else None
        titles, versions = {}, {}
        for document_id, title, version_id in self.db.execute(statement):
            if allowed is not None and version_id not in allowed:
                continue
            titles[document_id] = title
            versions[document_id] = version_id
        return titles, versions

    def pending_review_titles(self, organization_id: int, limit: int = 3) -> tuple[list[str], int]:
        """Judul dokumen yang isinya masih menunggu pemeriksaan (belum dicari chatbot)."""
        rows = self.db.execute(
            select(Document.title)
            .join(DocumentVersion, DocumentVersion.document_id == Document.id)
            .join(ExtractedContent, ExtractedContent.document_version_id == DocumentVersion.id)
            .where(
                Document.organization_id == organization_id,
                ExtractedContent.extraction_status == "completed",
                ExtractedContent.review_status == ReviewStatus.NEEDS_REVIEW,
            )
            .distinct()
            .order_by(Document.title)
        ).scalars().all()
        return list(rows[:limit]), len(rows)

    def get_unapproved_content_ids(
        self,
        extracted_content_ids: Iterable[int],
    ) -> set[int]:
        """ID konten yang tidak (lagi) berstatus approved atau sudah hilang."""
        ids = {
            content_id
            for content_id in extracted_content_ids
            if content_id is not None
        }

        if not ids:
            return set()

        approved = set(
            self.db.scalars(
                select(ExtractedContent.id).where(
                    ExtractedContent.id.in_(ids),
                    ExtractedContent.review_status
                    == ReviewStatus.APPROVED,
                )
            ).all()
        )

        return ids - approved

    def get_by_version_ids(
        self,
        document_version_ids: Iterable[int],
    ) -> dict[int, dict]:
        version_ids = {
            version_id
            for version_id in document_version_ids
            if version_id is not None
        }

        if not version_ids:
            return {}

        latest_versions = (
            select(
                DocumentVersion.document_id,
                func.max(DocumentVersion.version_number).label(
                    "latest_version_number"
                ),
            )
            .group_by(DocumentVersion.document_id)
            .subquery()
        )

        statement = (
            select(
                DocumentVersion.id.label("version_id"),
                DocumentVersion.version_number,
                Document.id.label("document_id"),
                Document.organization_id,
                Document.title,
                Document.document_type,
                Period.id.label("period_id"),
                Period.name.label("period_name"),
                Division.id.label("division_id"),
                Division.name.label("division_name"),
                Program.id.label("program_id"),
                Program.name.label("program_name"),
                latest_versions.c.latest_version_number,
            )
            .join(
                Document,
                Document.id == DocumentVersion.document_id,
            )
            .join(
                latest_versions,
                latest_versions.c.document_id == Document.id,
            )
            .outerjoin(Period, Period.id == Document.period_id)
            .outerjoin(Division, Division.id == Document.division_id)
            .outerjoin(Program, Program.id == Document.program_id)
            .where(DocumentVersion.id.in_(version_ids))
        )

        sources = {}

        for row in self.db.execute(statement):
            sources[row.version_id] = {
                "organization_id": row.organization_id,
                "document_id": row.document_id,
                "document_title": row.title,
                "document_type": row.document_type,
                "version_number": row.version_number,
                "is_latest_version": (
                    row.version_number
                    == row.latest_version_number
                ),
                "period_id": row.period_id,
                "period_name": row.period_name,
                "division_id": row.division_id,
                "division_name": row.division_name,
                "program_id": row.program_id,
                "program_name": row.program_name,
            }

        return sources
