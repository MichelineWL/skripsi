"""add extraction review status and audit trail

Konten yang sudah memiliki chunk sebelum fitur review ada ditandai
approved dengan jejak audit "migrate" agar pencarian lama tetap jalan,
tetapi jelas tercatat bahwa konten itu belum direview manusia.

Revision ID: 3c1d2e4f5a6b
Revises: ebdcd3b3f33b
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "3c1d2e4f5a6b"
down_revision: Union[str, Sequence[str], None] = "ebdcd3b3f33b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


MIGRATION_REVIEWER = "migrasi-sistem"
MIGRATION_NOTE = (
    "Disetujui otomatis saat migrasi karena sudah terindeks sebelum "
    "fitur review ada. Belum diperiksa manusia."
)


def upgrade() -> None:
    with op.batch_alter_table("extracted_contents") as batch_op:
        batch_op.add_column(
            sa.Column(
                "review_status",
                sa.String(length=20),
                nullable=False,
                server_default="needs_review",
            )
        )
        batch_op.add_column(sa.Column("reviewed_content", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("reviewed_by", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("review_note", sa.Text(), nullable=True))

    op.create_table(
        "extraction_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "extracted_content_id",
            sa.Integer(),
            sa.ForeignKey("extracted_contents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column("reviewer", sa.String(length=100), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_extraction_reviews_extracted_content_id",
        "extraction_reviews",
        ["extracted_content_id"],
    )

    indexed = "id IN (SELECT DISTINCT extracted_content_id FROM chunks)"
    op.execute(
        sa.text(
            "UPDATE extracted_contents SET review_status = 'approved', "
            "reviewed_by = :reviewer, reviewed_at = CURRENT_TIMESTAMP, "
            f"review_note = :note WHERE {indexed}"
        ).bindparams(reviewer=MIGRATION_REVIEWER, note=MIGRATION_NOTE)
    )
    op.execute(
        sa.text(
            "INSERT INTO extraction_reviews "
            "(extracted_content_id, action, reviewer, note, created_at) "
            "SELECT id, 'migrate', :reviewer, :note, CURRENT_TIMESTAMP "
            f"FROM extracted_contents WHERE {indexed}"
        ).bindparams(reviewer=MIGRATION_REVIEWER, note=MIGRATION_NOTE)
    )


def downgrade() -> None:
    op.drop_index(
        "ix_extraction_reviews_extracted_content_id",
        table_name="extraction_reviews",
    )
    op.drop_table("extraction_reviews")

    with op.batch_alter_table("extracted_contents") as batch_op:
        batch_op.drop_column("review_note")
        batch_op.drop_column("reviewed_at")
        batch_op.drop_column("reviewed_by")
        batch_op.drop_column("reviewed_content")
        batch_op.drop_column("review_status")
