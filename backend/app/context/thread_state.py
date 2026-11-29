"""What a thread is to the owner: needs him, answered, FYI, closed; read or new. One definition (pure) for the inbox
list, its tabs, the badge counts and the thread detail, so they can never disagree."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from app.contracts import CaseState
from app.db.enums import ApprovalStatus

ThreadStatus = Literal["needs_approval", "approved", "rejected", "fyi", "closed"]
DONE_STATES = (CaseState.closed, CaseState.resolved)


@dataclass(frozen=True)
class StatusFacts:
    state: CaseState
    pending_reply: bool  # a reply draft with text waits for his decision
    decided: tuple[ApprovalStatus, datetime] | None  # the newest approved or rejected reply approval and when asked
    pending_action: bool  # any action waiting for him or held by the rules
    requires_reply: bool | None  # the newest incoming message, None when the model has not read it
    last_from_owner: bool
    last_inbound_at: datetime | None


def _utc(stamp: datetime) -> datetime:
    return stamp if stamp.tzinfo is not None else stamp.replace(tzinfo=UTC)


def thread_status(facts: StatusFacts) -> ThreadStatus:
    """A decision only answers the mail that existed when the draft was made: anything newer needs him again."""
    if facts.state in DONE_STATES:
        return "closed"
    if facts.last_from_owner:
        return "approved"
    if facts.pending_reply:
        return "needs_approval"
    if facts.decided is not None:
        status, asked_at = facts.decided
        if facts.last_inbound_at is None or _utc(asked_at) >= _utc(facts.last_inbound_at):
            return "approved" if status is ApprovalStatus.approved else "rejected"
    if facts.requires_reply is False and not facts.pending_action:
        return "fyi"
    return "needs_approval"


def newest_decision(approvals: Sequence[tuple[ApprovalStatus, datetime]]) -> tuple[ApprovalStatus, datetime] | None:
    decided = [a for a in approvals if a[0] in (ApprovalStatus.approved, ApprovalStatus.rejected)]
    return max(decided, key=lambda a: _utc(a[1]), default=None)


def is_read(*, last_read_at: datetime | None, last_activity_at: datetime, last_from_owner: bool, closed: bool) -> bool:
    """New mail after his last look makes a thread unread again."""
    if closed or last_from_owner:
        return True
    return last_read_at is not None and _utc(last_read_at) >= _utc(last_activity_at)
