"""Mark a case done, and take it back.

Done expires the case's pending reply drafts. The done event lists the approvals it expired, so `reopen` restores
exactly those and not a draft that was replaced earlier. `closed` is terminal in the case state machine; reopening is
the owner undoing his own click, so it assigns the state it recorded instead of going through `transition`.

A draft answers the mail that existed when it was written. Reopen therefore restores the state always, but the
drafts only while that still holds: no newer mail on the thread (the tenant's reply opened a new case, or he answered
in Gmail), no newer draft version of the action and no newer reply draft on the case.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, exists, or_, select, update
from sqlalchemy.orm import Session, aliased

from app.context.thread_state import DONE_STATES
from app.contracts import ActionType, CaseState, Channel
from app.db.enums import ActionStatus, ApprovalStatus, CaseEventKind, TaskStatus
from app.db.models import ActionRow, Approval, Case, CaseEvent, CaseLink, MessageRow, TaskRow
from app.pipeline import case_repo

_DONE_NOTE = "Owner marked inbox thread as done."
_REOPEN_NOTE = "Owner reopened the thread."
_RESTORE_KEY = "expired_approvals"


@dataclass(frozen=True)
class Reopened:
    state: CaseState
    drafts_restored: bool  # False when the thread moved on: the old drafts stay expired


def mark_done(session: Session, company_id: UUID, case: Case, *, now: datetime) -> None:
    previous = case.state
    case.state = CaseState.closed
    case.resolved_at = now
    case.last_read_at = now
    case.snoozed_until = None
    expired = case_repo.close_case_pending(session, company_id, case.id)
    if previous is not CaseState.closed or expired:  # a Done that expired drafts is always undoable
        session.add(
            CaseEvent(
                company_id=company_id,
                case_id=case.id,
                kind=CaseEventKind.state_change,
                from_state=previous,
                to_state=CaseState.closed,
                note=_DONE_NOTE,
                actor="owner",
                payload={_RESTORE_KEY: [str(approval_id) for approval_id in expired]},
            )
        )


def reopen(session: Session, company_id: UUID, case: Case, *, now: datetime) -> Reopened:
    """Back to the state before Done, with the drafts Done expired pending again while they still answer the thread.
    A case that is not done stays as it is; a repeat restores nothing twice."""
    if case.state not in DONE_STATES:
        return Reopened(case.state, False)
    done = session.scalar(
        select(CaseEvent)
        .where(
            CaseEvent.company_id == company_id,
            CaseEvent.case_id == case.id,
            CaseEvent.kind == CaseEventKind.state_change,
            CaseEvent.to_state.in_(DONE_STATES),
        )
        .order_by(CaseEvent.created_at.desc())
        .limit(1)
    )
    if done is not None and done.actor != "owner":  # the system closed it after his last Done: nothing of his to undo
        done = None
    before = done.from_state if done is not None and done.from_state not in (None, *DONE_STATES) else CaseState.open
    case.state = before
    case.resolved_at = None
    session.add(
        CaseEvent(
            company_id=company_id,
            case_id=case.id,
            kind=CaseEventKind.state_change,
            from_state=CaseState.closed,
            to_state=before,
            note=_REOPEN_NOTE,
            actor="owner",
        )
    )
    restored = False
    ids = _expired_ids(done.payload) if done is not None else []
    if done is not None and ids and not _thread_moved_on(session, company_id, case, done.created_at):
        restored = _restore_drafts(session, company_id, case.id, ids)
    session.flush()
    return Reopened(before, restored)


def _expired_ids(payload: dict[str, Any] | None) -> list[UUID]:
    """The approval ids Done recorded; anything malformed is skipped, never an error on Undo."""
    raw = payload.get(_RESTORE_KEY) if isinstance(payload, dict) else None
    out: list[UUID] = []
    for item in raw if isinstance(raw, list) else []:
        try:
            out.append(UUID(str(item)))
        except ValueError:
            continue
    return out


def _thread_moved_on(session: Session, company_id: UUID, case: Case, since: datetime) -> bool:
    """Mail on this thread after Done: his own reply from Gmail, or the tenant's, which opened a new case."""
    own = (
        select(MessageRow.thread_ref, MessageRow.channel, MessageRow.sender_identity)
        .join(CaseLink, CaseLink.message_id == MessageRow.id)
        .where(CaseLink.company_id == company_id, CaseLink.case_id == case.id)
    )
    rows = session.execute(own).all()
    refs = {ref for ref, _, _ in rows if ref}
    wa_senders = {sender for _, channel, sender in rows if channel is Channel.whatsapp}
    same_thread: list[ColumnElement[bool]] = []
    if refs:
        same_thread.append(MessageRow.thread_ref.in_(refs))
    if wa_senders:
        same_thread.append((MessageRow.channel == Channel.whatsapp) & MessageRow.sender_identity.in_(wa_senders))
    if not same_thread:
        return False
    return bool(
        session.scalar(
            select(exists().where(MessageRow.company_id == company_id, MessageRow.sent_at > since, or_(*same_thread)))
        )
    )


def _restore_drafts(session: Session, company_id: UUID, case_id: UUID, approval_ids: list[UUID]) -> bool:
    live = aliased(Approval)  # an action keeps at most one live card: a newer one (any version) means this is stale
    other_live = (
        select(live.id)
        .where(
            live.action_id == Approval.action_id,
            live.status.in_([ApprovalStatus.pending, ApprovalStatus.approved]),
        )
        .exists()
    )
    newer_action = aliased(ActionRow)  # a newer reply draft on the case answers a later state of the thread
    superseded_by_newer = (
        select(newer_action.id)
        .where(
            newer_action.case_id == ActionRow.case_id,
            newer_action.type == ActionType.reply_draft,
            newer_action.created_at > ActionRow.created_at,
        )
        .exists()
    )
    current = (
        select(ActionRow.id)
        .where(
            ActionRow.id == Approval.action_id,
            ActionRow.case_id == case_id,
            ActionRow.draft_version == Approval.draft_version,
            ~superseded_by_newer,
        )
        .exists()
    )
    restored = (
        session.execute(
            update(Approval)
            .where(
                Approval.company_id == company_id,
                Approval.id.in_(approval_ids),
                Approval.status == ApprovalStatus.expired,
                ~other_live,
                current,
            )
            .values(status=ApprovalStatus.pending)
            .returning(Approval.action_id)
        )
        .scalars()
        .all()
    )
    if not restored:
        return False
    session.execute(
        update(ActionRow)
        .where(
            ActionRow.company_id == company_id, ActionRow.id.in_(restored), ActionRow.status == ActionStatus.superseded
        )
        .values(status=ActionStatus.pending_approval)
    )
    session.execute(  # the "approve this" task went with the card
        update(TaskRow)
        .where(
            TaskRow.company_id == company_id,
            TaskRow.action_id.in_(restored),
            TaskRow.source == "approval",
            TaskRow.status == TaskStatus.done,
        )
        .values(status=TaskStatus.open)
    )
    return True
