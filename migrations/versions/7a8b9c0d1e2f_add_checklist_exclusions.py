"""add checklist exclusions

Revision ID: 7a8b9c0d1e2f
Revises: 3c1d2e4f5a6b
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "7a8b9c0d1e2f"
down_revision: Union[str, Sequence[str], None] = "3c1d2e4f5a6b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "checklist_exclusions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "program_id",
            sa.Integer(),
            sa.ForeignKey("programs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("document_type", sa.String(length=100), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("excluded_by", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "program_id",
            "document_type",
            name="uq_checklist_exclusion_program_type",
        ),
    )


def downgrade() -> None:
    op.drop_table("checklist_exclusions")
