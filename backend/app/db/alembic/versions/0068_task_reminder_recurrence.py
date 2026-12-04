"""Add recurrence, amount_eur, and category to tasks for owner bill reminders

Revision ID: 0068
Revises: 0067
Create Date: 2026-12-04 17:15:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0068"
down_revision: str | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("recurrence", sa.String(length=16), nullable=False, server_default="none"))
    op.add_column("tasks", sa.Column("amount_eur", sa.Numeric(precision=10, scale=2), nullable=True))
    op.add_column("tasks", sa.Column("category", sa.String(length=32), nullable=False, server_default="general"))


def downgrade() -> None:
    op.drop_column("tasks", "category")
    op.drop_column("tasks", "amount_eur")
    op.drop_column("tasks", "recurrence")
