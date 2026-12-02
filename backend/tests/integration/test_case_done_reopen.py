"""Done keeps a way back: reopening restores the drafts Done expired, and only those."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import ActionType, CaseState, Category, Channel, Direction, Urgency
from app.db.enums import ActionStatus, ApprovalStatus, LinkMethod
from app.db.models import ActionRow, Approval, Case, CaseEvent, CaseLink, Company, MessageRow, RawEvent
from app.pipeline import approvals, case_done, case_repo

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
PAYLOAD = {"kind": "reply_draft", "channel": "gmail", "subject": "Re: Lekkage", "body_variants": ["A", "B"]}


def _case_with_draft(db: Session, company: Company) -> tuple[Case, ActionRow, Approval]:
    case_id = case_repo.create_case(db, company.id, None, Category.maintenance, Urgency.high)
    action = ActionRow(
        company_id=company.id, case_id=case_id, type=ActionType.reply_draft, payload=PAYLOAD, rationale="r",
        context_ref=[], status=ActionStatus.pending_approval,
    )  # fmt: skip
    db.add(action)
    db.flush()
    approval_id = approvals.open_approval(db, company.id, action.id, 1, urgency=Urgency.high, now=NOW)
    case = db.get(Case, case_id)
    approval = db.get(Approval, approval_id)
    assert case is not None
    assert approval is not None
    return case, action, approval


def test_done_expires_the_draft_and_reopen_brings_it_back(db: Session, company: Company) -> None:
    case, action, approval = _case_with_draft(db, company)
    case_done.mark_done(db, company.id, case, now=NOW)
    db.refresh(approval)
    db.refresh(action)
    assert (case.state, approval.status, action.status) == (
        CaseState.closed,
        ApprovalStatus.expired,
        ActionStatus.superseded,
    )

    reopened = case_done.reopen(db, company.id, case, now=NOW)
    db.refresh(approval)
    db.refresh(action)
    assert (reopened.state, reopened.drafts_restored) == (CaseState.open, True)
    assert (case.state, case.resolved_at) == (CaseState.open, None)
    assert (approval.status, action.status) == (ApprovalStatus.pending, ActionStatus.pending_approval)


def test_reopen_restores_the_state_before_done(db: Session, company: Company) -> None:
    case, _, _ = _case_with_draft(db, company)
    case.state = CaseState.waiting_on_owner
    db.flush()
    case_done.mark_done(db, company.id, case, now=NOW)
    assert case_done.reopen(db, company.id, case, now=NOW).state is CaseState.waiting_on_owner


def test_reopen_leaves_a_draft_that_expired_before_done_alone(db: Session, company: Company) -> None:
    case, action, approval = _case_with_draft(db, company)
    case_repo.expire_card(db, company.id, action.id)  # replaced earlier, not by Done
    case_done.mark_done(db, company.id, case, now=NOW)
    case_done.reopen(db, company.id, case, now=NOW)
    db.refresh(approval)
    assert approval.status is ApprovalStatus.expired


def test_reopen_twice_or_on_an_open_case_changes_nothing(db: Session, company: Company) -> None:
    case, _, approval = _case_with_draft(db, company)
    assert case_done.reopen(db, company.id, case, now=NOW).state is CaseState.open  # never done
    case_done.mark_done(db, company.id, case, now=NOW)
    case_done.reopen(db, company.id, case, now=NOW)
    case_done.reopen(db, company.id, case, now=NOW)
    db.refresh(approval)
    assert approval.status is ApprovalStatus.pending
    live = db.scalars(
        select(Approval).where(Approval.action_id == approval.action_id, Approval.status == ApprovalStatus.pending)
    ).all()
    assert len(live) == 1


def test_reopen_skips_a_draft_whose_version_was_asked_again_meanwhile(db: Session, company: Company) -> None:
    """A live approval for that version exists: restoring the old one would break `uq_approvals_live`."""
    case, action, approval = _case_with_draft(db, company)
    case_done.mark_done(db, company.id, case, now=NOW)
    again = Approval(company_id=company.id, action_id=action.id, draft_version=approval.draft_version)
    db.add(again)
    db.flush()
    case_done.reopen(db, company.id, case, now=NOW)
    db.refresh(approval)
    assert approval.status is ApprovalStatus.expired
    assert again.status is ApprovalStatus.pending


def _mail(db: Session, company: Company, case: Case, *, at: datetime, thread: str, linked: bool) -> None:
    raw = RawEvent(company_id=company.id, provider=Channel.gmail, provider_msg_id=f"raw-{uuid4()}", payload={})
    db.add(raw)
    db.flush()
    msg = MessageRow(
        company_id=company.id, raw_event_id=raw.id, channel=Channel.gmail, provider_msg_id=raw.provider_msg_id,
        thread_ref=thread, sender_identity="tenant@example.test", direction=Direction.inbound, sent_at=at, text="x",
    )  # fmt: skip
    db.add(msg)
    db.flush()
    if linked:
        db.add(CaseLink(company_id=company.id, case_id=case.id, message_id=msg.id, method=LinkMethod.thread))
        db.flush()


def test_reopen_keeps_the_state_but_not_the_drafts_when_the_thread_moved_on(db: Session, company: Company) -> None:
    """The tenant wrote again after Done and got a new case, or he answered from Gmail: the old draft is stale."""
    case, _, approval = _case_with_draft(db, company)
    _mail(db, company, case, at=datetime(2020, 1, 1, tzinfo=UTC), thread="thr-1", linked=True)
    case_done.mark_done(db, company.id, case, now=NOW)
    _mail(db, company, case, at=datetime.now(UTC) + timedelta(hours=1), thread="thr-1", linked=False)
    reopened = case_done.reopen(db, company.id, case, now=NOW)
    db.refresh(approval)
    assert (reopened.state, reopened.drafts_restored) == (CaseState.open, False)
    assert approval.status is ApprovalStatus.expired


def test_reopen_restores_when_the_only_newer_mail_is_on_another_thread(db: Session, company: Company) -> None:
    case, _, approval = _case_with_draft(db, company)
    _mail(db, company, case, at=datetime(2020, 1, 1, tzinfo=UTC), thread="thr-1", linked=True)
    case_done.mark_done(db, company.id, case, now=NOW)
    _mail(db, company, case, at=datetime.now(UTC) + timedelta(hours=1), thread="thr-other", linked=False)
    assert case_done.reopen(db, company.id, case, now=NOW).drafts_restored is True
    db.refresh(approval)
    assert approval.status is ApprovalStatus.pending


def test_reopen_never_restores_an_older_version_next_to_a_newer_one(db: Session, company: Company) -> None:
    """Done, then a redraft made v2 pending on the same action: v1 coming back would be two live cards."""
    case, action, v1 = _case_with_draft(db, company)
    case_done.mark_done(db, company.id, case, now=NOW)
    action.draft_version = 2
    v2 = Approval(company_id=company.id, action_id=action.id, draft_version=2, status=ApprovalStatus.pending)
    db.add(v2)
    db.flush()
    assert case_done.reopen(db, company.id, case, now=NOW).drafts_restored is False
    db.refresh(v1)
    assert (v1.status, v2.status) == (ApprovalStatus.expired, ApprovalStatus.pending)


def test_reopen_does_not_restore_a_draft_when_the_case_has_a_newer_reply_draft(db: Session, company: Company) -> None:
    case, _, old = _case_with_draft(db, company)
    case_done.mark_done(db, company.id, case, now=NOW)
    newer = ActionRow(
        company_id=company.id, case_id=case.id, type=ActionType.reply_draft, payload=PAYLOAD, rationale="r",
        context_ref=[], status=ActionStatus.pending_approval, created_at=datetime.now(UTC) + timedelta(hours=1),
    )  # fmt: skip
    db.add(newer)
    db.flush()
    assert case_done.reopen(db, company.id, case, now=NOW).drafts_restored is False
    db.refresh(old)
    assert old.status is ApprovalStatus.expired


def test_a_malformed_restore_list_reopens_the_state_and_restores_nothing(db: Session, company: Company) -> None:
    case, _, approval = _case_with_draft(db, company)
    case_done.mark_done(db, company.id, case, now=NOW)
    event = db.scalars(select(CaseEvent).where(CaseEvent.case_id == case.id, CaseEvent.actor == "owner")).one()
    event.payload = {"expired_approvals": ["not-a-uuid", 7, None]}
    db.flush()
    reopened = case_done.reopen(db, company.id, case, now=NOW)
    db.refresh(approval)
    assert (reopened.state, reopened.drafts_restored) == (CaseState.open, False)
    assert approval.status is ApprovalStatus.expired


def test_a_done_on_an_already_closed_case_still_records_the_drafts_it_expired(db: Session, company: Company) -> None:
    """The system closed it, a draft was still pending, he clicked Done: that click is undoable too."""
    case, _, approval = _case_with_draft(db, company)
    case.state = CaseState.closed
    db.flush()
    case_done.mark_done(db, company.id, case, now=NOW)
    db.refresh(approval)
    assert approval.status is ApprovalStatus.expired
    assert case_done.reopen(db, company.id, case, now=NOW).drafts_restored is True
    db.refresh(approval)
    assert approval.status is ApprovalStatus.pending
