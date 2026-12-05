"""Add configurable email_signature and signature_enabled to owner_personas

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-05 15:36:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("owner_personas", sa.Column("email_signature", sa.Text(), nullable=True))
    op.add_column(
        "owner_personas",
        sa.Column("signature_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )


def downgrade() -> None:
    op.drop_column("owner_personas", "signature_enabled")
    op.drop_column("owner_personas", "email_signature")
