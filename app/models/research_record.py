from datetime import datetime, timezone

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ResearchRecord(Base):
    """Satu baris log penelitian (tanya-jawab, peserta, jawaban UAT) saat
    aplikasi memakai Postgres. Isinya JSON yang sama dengan berkas JSONL lokal."""

    __tablename__ = "research_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
