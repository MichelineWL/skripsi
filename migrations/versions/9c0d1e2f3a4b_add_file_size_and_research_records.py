"""add file size to versions and research_records for deploy logs

Revision ID: 9c0d1e2f3a4b
Revises: 8b9c0d1e2f3a
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "9c0d1e2f3a4b"
down_revision: Union[str, Sequence[str], None] = "8b9c0d1e2f3a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("document_versions") as batch:
        batch.add_column(sa.Column("file_size", sa.Integer(), nullable=True))

    op.create_table(
        "research_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(length=50), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_research_records_kind", "research_records", ["kind"])


def downgrade() -> None:
    op.drop_index("ix_research_records_kind", table_name="research_records")
    op.drop_table("research_records")
    with op.batch_alter_table("document_versions") as batch:
        batch.drop_column("file_size")
