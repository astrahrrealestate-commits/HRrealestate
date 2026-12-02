"""case events can carry a machine-readable payload

Revision ID: 0065
Revises: 0064
Create Date: 2026-12-02 10:00:00

Marking a thread done expires its pending reply drafts. The done event now lists the approvals it expired, so
reopening the thread restores exactly those drafts and no draft that was replaced earlier. Null for older events.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0065"
down_revision: str | None = "0064"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("case_events", sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column("case_events", "payload")
