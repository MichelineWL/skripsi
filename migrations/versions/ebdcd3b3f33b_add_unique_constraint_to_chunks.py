
"""add unique constraint to chunks

Revision ID: ebdcd3b3f33b
Revises: 665344fa4f7c
"""

from typing import Sequence, Union

from alembic import op


revision: str = "ebdcd3b3f33b"
down_revision: Union[str, Sequence[str], None] = "665344fa4f7c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("chunks") as batch_op:
        batch_op.create_unique_constraint(
            "uq_chunk_extracted_content_index",
            ["extracted_content_id", "chunk_index"],
        )


def downgrade() -> None:
    with op.batch_alter_table("chunks") as batch_op:
        batch_op.drop_constraint(
            "uq_chunk_extracted_content_index",
            type_="unique",
        )
