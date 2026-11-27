from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ExtractionReview(Base):
    """Jejak audit setiap tindakan reviewer atas hasil ekstraksi."""

    __tablename__ = "extraction_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    extracted_content_id: Mapped[int] = mapped_column(
        ForeignKey("extracted_contents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # approve | reject | correct | unpublish | migrate
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    reviewer: Mapped[str] = mapped_column(String(100), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
