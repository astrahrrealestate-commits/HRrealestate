"""`draft-open`: which waiting drafts are Harjot's, and replacing the untouched ones a newer mail's draft overtakes.

A draft is replaced only when it plainly answers an earlier mail of the same conversation: every mail it cites came in
before the newest one, on its thread or from its sender. Chasers and composed mails (no cited mail), drafts to another
party and drafts for later mail stay. So does anything Harjot edited, asked for (it has a revision) or approved.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import ActionType, Direction
from app.db.enums import ApprovalStatus
from app.db.models import ActionRevision, ActionRow, Approval, MessageRow
from app.pipeline.case_repo import expire_card


def _replies(session: Session, company_id: UUID, case_id: UUID) -> list[tuple[ActionRow, ApprovalStatus]]:
    rows = session.execute(
        select(ActionRow, Approval.status)
        .join(Approval, (Approval.action_id == ActionRow.id) & (Approval.company_id == company_id))
        .where(
            ActionRow.company_id == company_id,
            ActionRow.case_id == case_id,
            ActionRow.type == ActionType.reply_draft,
        )
    )
    return [(action, status) for action, status in rows]


def _his(session: Session, company_id: UUID, action: ActionRow) -> bool:
    """He changed it, or asked for it: both leave a revision (a plain pipeline draft has none)."""
    revision = select(ActionRevision.id).where(
        ActionRevision.company_id == company_id, ActionRevision.action_id == action.id
    )
    return action.draft_version > 1 or session.scalar(revision.limit(1)) is not None


def owner_acted(session: Session, company_id: UUID, case_id: UUID) -> bool:
    """A reply of the case he is editing, has written or asked for, or has approved: no new draft goes beside it."""
    decided = (ApprovalStatus.approved, ApprovalStatus.edited)
    return any(
        status in decided or (status is ApprovalStatus.pending and _his(session, company_id, action))
        for action, status in _replies(session, company_id, case_id)
    )


def _answers_earlier(session: Session, action: ActionRow, newest: MessageRow) -> bool:
    if not action.context_ref:
        return False
    cited = session.scalars(
        select(MessageRow).where(MessageRow.company_id == newest.company_id, MessageRow.id.in_(action.context_ref))
    ).all()
    return len(cited) == len(action.context_ref) and all(
        m.direction is Direction.inbound
        and m.sent_at < newest.sent_at
        and (m.thread_ref == newest.thread_ref or m.sender_identity == newest.sender_identity)
        for m in cited
    )


def replace_older(session: Session, company_id: UUID, case_id: UUID, message_id: UUID) -> bool:
    """When the message has a waiting reply, expire the untouched ones it overtakes. False: it has none, so nothing
    changes. Safe to repeat."""
    newest = session.scalar(select(MessageRow).where(MessageRow.company_id == company_id, MessageRow.id == message_id))
    pending = [a for a, status in _replies(session, company_id, case_id) if status is ApprovalStatus.pending]
    if newest is None or not any(message_id in a.context_ref for a in pending):
        return False
    for action in pending:
        if not _his(session, company_id, action) and _answers_earlier(session, action, newest):
            expire_card(session, company_id, action.id, draft_version=1)  # an edit made meanwhile is version 2
    return True
