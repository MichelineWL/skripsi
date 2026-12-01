from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Folder(Base):
    """Folder satu tingkat untuk merapikan dokumen sebuah organisasi.

    Folder hanya pengelompokan: dokumen tanpa folder tetap sah, dan
    menghapus folder tidak menghapus dokumennya.
    """

    __tablename__ = "folders"

    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_folder_organization_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
