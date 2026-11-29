"""waits remember the chaser card they drafted

Revision ID: 0064
Revises: 0063
Create Date: 2026-11-29 14:00:00

`waits.chaser_action_id` names the one action (chaser or escalation) the follow-up ladder drafted for a wait, so an
answer or the next step expires exactly that card and no other pending draft of the case. Null for older waits.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0064"
down_revision: str | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("waits", sa.Column("chaser_action_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_waits_chaser_action_id_actions"), "waits", "actions", ["chaser_action_id"], ["id"]
    )
    op.create_index(op.f("ix_waits_chaser_action_id"), "waits", ["chaser_action_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_waits_chaser_action_id"), table_name="waits")
    op.drop_constraint(op.f("fk_waits_chaser_action_id_actions"), "waits", type_="foreignkey")
    op.drop_column("waits", "chaser_action_id")
