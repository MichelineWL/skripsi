from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ChecklistExclusion(Base):
    """Penanda bahwa jenis dokumen wajib memang tidak berlaku untuk program.

    Dibuat manusia dengan alasan, sehingga "tidak berlaku" dapat
    dibedakan dari "belum ditemukan".
    """

    __tablename__ = "checklist_exclusions"

    __table_args__ = (
        UniqueConstraint(
            "program_id",
            "document_type",
            name="uq_checklist_exclusion_program_type",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    program_id: Mapped[int] = mapped_column(
        ForeignKey("programs.id", ondelete="CASCADE"),
        nullable=False,
    )
    document_type: Mapped[str] = mapped_column(String(100), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    excluded_by: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
