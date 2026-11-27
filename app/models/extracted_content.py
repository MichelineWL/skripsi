from datetime import datetime, timezone

from sqlalchemy import ForeignKey, String, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ReviewStatus:
    """Status review hasil ekstraksi (FR04).

    Hanya konten berstatus APPROVED yang boleh masuk indeks pencarian.
    """

    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"
    REJECTED = "rejected"

    ALL = (NEEDS_REVIEW, APPROVED, REJECTED)


class ExtractedContent(Base):
    __tablename__ = "extracted_contents"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_version_id: Mapped[int] = mapped_column(
        ForeignKey("document_versions.id"),
        nullable=False,
    )
    extraction_method: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    # Teks mentah dari parser. Tidak pernah ditimpa oleh reviewer.
    content: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    review_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ReviewStatus.NEEDS_REVIEW,
        server_default=ReviewStatus.NEEDS_REVIEW,
    )
    # Koreksi reviewer; None berarti teks mentah dipakai apa adanya.
    reviewed_content: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    reviewed_by: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    review_note: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    @property
    def effective_content(self) -> str:
        """Teks yang dipakai untuk chunking dan pencarian."""
        if self.reviewed_content is not None:
            return self.reviewed_content

        return self.content
