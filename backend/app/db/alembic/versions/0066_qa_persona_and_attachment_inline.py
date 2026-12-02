"""Add attachments.is_inline and clean up mock persona labels

Revision ID: 0066
Revises: 0065
Create Date: 2026-12-02 15:30:00

Stores `attachments.is_inline` so inline CID/signature images can be filtered deterministically,
and normalizes legacy `"Harjot (mock persona)"` rows to `"Harjot Singh"`.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0066"
down_revision: str | None = "0065"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "attachments",
        sa.Column("is_inline", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.execute(
        "UPDATE owner_personas SET name = 'Harjot Singh' "
        "WHERE is_default = true AND name = 'Harjot (mock persona)'"
    )
    op.execute(
        "UPDATE actions SET persona_name = 'Harjot Singh' "
        "WHERE persona_name = 'Harjot (mock persona)'"
    )


def downgrade() -> None:
    op.drop_column("attachments", "is_inline")
