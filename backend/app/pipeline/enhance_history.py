"""Non-destructive enhance commit, baseline snapshotting, and undo (Bug 30)."""

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.contracts import ActionType, Urgency
from app.core.errors import NotFoundError
from app.core.ids import new_id
from app.db.enums import ActionStatus, ApprovalStatus
from app.db.models import ActionRevision, ActionRow, Approval, Case
from app.pipeline import dashboard_decisions, propose
from app.pipeline.supersede import supersede_draft


def ensure_baseline_revision(session: Session, company_id: UUID, action: ActionRow) -> None:
    """Persist the pre-enhance payload of `action.draft_version` so Undo can restore it cleanly."""
    exists_row = session.scalar(
        select(ActionRevision.id).where(
            ActionRevision.company_id == company_id,
            ActionRevision.action_id == action.id,
            ActionRevision.draft_version == action.draft_version,
        )
    )
    if exists_row is not None:
        return
    session.add(
        ActionRevision(
            company_id=company_id,
            action_id=action.id,
            draft_version=action.draft_version,
            payload=dict(action.payload or {}),
            edited_by=f"baseline:{action.draft_version}",
        )
    )
    session.flush()


def _latest_pending_reply(
    session: Session, company_id: UUID, case_id: UUID
) -> tuple[ActionRow, Approval, Urgency] | None:
    row = session.execute(
        select(ActionRow, Approval, Case.urgency)
        .join(Approval, Approval.action_id == ActionRow.id)
        .join(Case, Case.id == ActionRow.case_id)
        .where(
            ActionRow.company_id == company_id,
            ActionRow.case_id == case_id,
            ActionRow.type == ActionType.reply_draft,
            ActionRow.status == ActionStatus.pending_approval,
            Approval.company_id == company_id,
            Approval.status == ApprovalStatus.pending,
            Approval.draft_version == ActionRow.draft_version,
        )
        .order_by(ActionRow.draft_version.desc(), ActionRow.id.desc())
        .limit(1)
    ).first()
    return (row[0], row[1], row[2]) if row is not None else None


def commit_enhanced_draft(
    engine: Engine,
    company_id: UUID,
    case_id: UUID,
    *,
    variants: Sequence[str],
    commitments: Sequence[str] = (),
) -> tuple[bool, tuple[str, ...], tuple[str, ...], UUID | None, int | None, str | None]:
    """Persist an owner-accepted enhanced preview as a new draft revision (keeping Undo baseline)."""
    cleaned = [str(v).strip() for v in variants if str(v).strip()][:2]
    if not cleaned:
        return False, (), (), None, None, "No enhanced draft text provided."
    now = datetime.now(UTC)
    turn_key = f"enhance:{new_id()}"
    with Session(engine) as session, session.begin():
        live = _latest_pending_reply(session, company_id, case_id)
        if live is None:
            return False, (), (), None, None, "No pending draft available to update."
        action, approval, urgency = live
        if action.context_ref:
            propose.lock_message(session, action.context_ref[0])
        ensure_baseline_revision(session, company_id, action)
        revision = supersede_draft(
            session,
            company_id,
            approval.id,
            cleaned,
            editor=turn_key,
            urgency=urgency,
            now=now,
            commitments=list(commitments),
        )
        if revision is None:
            return False, (), (), None, None, "Draft changed before accept; please reload."
        dashboard_decisions.resolve_feed(session, company_id, approval.id, at=now)
    return True, tuple(cleaned), tuple(commitments), revision.approval_id, revision.draft_version, None


def undo_enhanced_draft(
    engine: Engine, company_id: UUID, case_id: UUID
) -> tuple[bool, tuple[str, ...], tuple[str, ...], UUID | None, int | None, str | None]:
    """Restore the most recent prior `ActionRevision` payload onto the live pending reply draft."""
    now = datetime.now(UTC)
    turn_key = f"undo:{new_id()}"
    with Session(engine) as session, session.begin():
        case = session.get(Case, case_id)
        if case is None or case.company_id != company_id:
            raise NotFoundError("Thread not found")
        live = _latest_pending_reply(session, company_id, case_id)
        if live is None:
            return False, (), (), None, None, "No pending draft available to restore."
        action, approval, urgency = live
        prev = session.scalar(
            select(ActionRevision)
            .where(
                ActionRevision.company_id == company_id,
                ActionRevision.action_id == action.id,
                ActionRevision.draft_version < action.draft_version,
            )
            .order_by(ActionRevision.draft_version.desc(), ActionRevision.id.desc())
            .limit(1)
        )
        if prev is None or not isinstance(prev.payload, dict):
            return False, (), (), None, None, "No earlier draft version found to undo."
        prev_variants = [str(v) for v in (prev.payload.get("body_variants") or ()) if str(v).strip()][:2]
        if not prev_variants:
            return False, (), (), None, None, "Earlier draft version contained no text."
        prev_commitments = [str(c) for c in (prev.payload.get("commitments") or ())]
        if action.context_ref:
            propose.lock_message(session, action.context_ref[0])
        revision = supersede_draft(
            session,
            company_id,
            approval.id,
            prev_variants,
            editor=turn_key,
            urgency=urgency,
            now=now,
            commitments=prev_commitments,
        )
        if revision is None:
            return False, (), (), None, None, "Draft changed concurrently; could not undo."
    return True, tuple(prev_variants), tuple(prev_commitments), revision.approval_id, revision.draft_version, None
