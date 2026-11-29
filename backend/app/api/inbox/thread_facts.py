"""One light row of facts per thread of the company, so filters, tabs, sorting and counts run over every thread and
not only the page on screen. Columns only: no message bodies are read here."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, NamedTuple
from uuid import UUID

from sqlalchemy import Uuid, any_, bindparam, exists, func, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from app.api.inbox.sender_of import thread_label
from app.context.sender_label import SenderLabel
from app.context.shown_sender import sender_person_ids
from app.context.thread_state import DONE_STATES, StatusFacts, ThreadStatus, is_read, newest_decision, thread_status
from app.contracts import ActionType, Channel, Direction, OutboundMode
from app.db.enums import ActionStatus, ApprovalStatus, PersonKind, SendStatus
from app.db.models import (
    ActionRow,
    Approval,
    Case,
    CaseLink,
    Company,
    LeaseParty,
    MessageRow,
    Person,
    Send,
    UnderstandingRow,
)
from app.db.models.ingestion import not_chat_only

_NEVER_OFFERED = (ActionStatus.superseded, ActionStatus.exception, ActionStatus.rejected, ActionStatus.failed)
_EPOCH = datetime.min.replace(tzinfo=UTC)


class _Msg(NamedTuple):
    id: UUID
    channel: Channel
    thread_ref: str | None
    sent_at: datetime
    direction: Direction
    sender_identity: str
    person_id: UUID | None
    role_pass: Any
    has_role_pass: bool | None
    case_id: UUID | None

    @property
    def meta(self) -> dict[str, Any]:
        return {"sender_role_pass": self.role_pass} if self.has_role_pass else {}


@dataclass
class _Replies:
    """The reply drafts of one case."""

    newest: tuple[datetime, UUID, ActionStatus, bool] | None = None  # created, action, status, has text
    approvals: list[tuple[UUID, ApprovalStatus, datetime]] = field(default_factory=list)
    pending_action: bool = False

    def waiting_draft(self) -> bool:
        if self.newest is None:
            return False
        _, action_id, status, has_text = self.newest
        return (
            has_text
            and status not in _NEVER_OFFERED
            and any(a == action_id and s is ApprovalStatus.pending for a, s, _ in self.approvals)
        )


@dataclass(frozen=True)
class ThreadFacts:
    case_id: UUID
    category: str
    urgency: str
    status: ThreadStatus
    is_read: bool
    activity_at: datetime
    snoozed_until: datetime | None
    channel: str
    who: str  # sender kind: tenant, contractor, legal, vve, business, prospect or contact
    audience: str  # tenants, contractors, inquiries or others


def _messages_by_case(session: Session, company_id: UUID) -> dict[UUID, list[_Msg]]:
    """Each case's messages: the linked ones, plus unlinked ones of the same thread (as the thread view shows)."""
    rows = session.execute(
        select(
            MessageRow.id,
            MessageRow.channel,
            MessageRow.thread_ref,
            MessageRow.sent_at,
            MessageRow.direction,
            MessageRow.sender_identity,
            MessageRow.person_id,
            MessageRow.meta["sender_role_pass"].astext,
            MessageRow.meta.has_key("sender_role_pass"),
            CaseLink.case_id,
        )
        .outerjoin(CaseLink, (CaseLink.message_id == MessageRow.id) & (CaseLink.company_id == company_id))
        .where(MessageRow.company_id == company_id, not_chat_only())
    ).all()
    by_case: dict[UUID, list[_Msg]] = defaultdict(list)
    loose: dict[tuple[Channel, str], list[_Msg]] = defaultdict(list)
    for msg in (_Msg(*row) for row in rows):
        if msg.case_id is not None:
            by_case[msg.case_id].append(msg)
        elif msg.thread_ref:
            loose[(msg.channel, msg.thread_ref)].append(msg)
    for messages in by_case.values():
        for ref in {(m.channel, m.thread_ref) for m in messages if m.thread_ref}:
            messages.extend(loose.get((ref[0], ref[1] or ""), ()))
        messages.sort(key=lambda m: (m.sent_at or _EPOCH, m.id))
    return by_case


def _replies_by_case(session: Session, company_id: UUID) -> dict[UUID, _Replies]:
    rows = session.execute(
        select(
            ActionRow.case_id,
            ActionRow.id,
            ActionRow.type,
            ActionRow.status,
            ActionRow.created_at,
            func.coalesce(ActionRow.payload["body_variants"][0].astext, ActionRow.payload["text"].astext,
                          ActionRow.payload["body"].astext).is_not(None),
            Approval.status,
            Approval.created_at,
        )
        .outerjoin(Approval, (Approval.action_id == ActionRow.id) & (Approval.company_id == company_id))
        .where(ActionRow.company_id == company_id)
    ).all()  # fmt: skip
    found: dict[UUID, _Replies] = defaultdict(_Replies)
    for case_id, action_id, kind, status, created, has_text, approval, asked_at in rows:
        replies = found[case_id]
        replies.pending_action |= status in (ActionStatus.pending_approval, ActionStatus.exception)
        if kind is not ActionType.reply_draft:
            continue
        if replies.newest is None or created > replies.newest[0]:
            replies.newest = (created, action_id, status, bool(has_text))
        if approval is not None:
            replies.approvals.append((action_id, approval, asked_at))
    return found


def _sent_at_by_case(session: Session, company_id: UUID) -> dict[UUID, datetime]:
    """In send mode a reply the sender dispatched counts as his answer before the mailbox syncs it back."""
    sending = exists().where(Company.id == company_id, Company.outbound_mode == OutboundMode.send)
    rows = session.execute(
        select(ActionRow.case_id, func.max(Send.attempted_at))
        .join(Send, (Send.action_id == ActionRow.id) & (Send.company_id == company_id))
        .where(
            ActionRow.company_id == company_id,
            ActionRow.type == ActionType.reply_draft,
            Send.status == SendStatus.sent,
            Send.channel != Channel.dashboard,
            sending,
        )
        .group_by(ActionRow.case_id)
    ).all()
    return {case_id: at for case_id, at in rows if at is not None}


def _understandings(session: Session, company_id: UUID, ids: set[UUID]) -> dict[UUID, dict[str, Any]]:
    rows = session.execute(
        select(UnderstandingRow.message_id, UnderstandingRow.body).where(
            UnderstandingRow.company_id == company_id,
            UnderstandingRow.message_id == any_(bindparam(None, list(ids), type_=ARRAY(Uuid))),
        )
    ).all()
    return {message_id: body for message_id, body in rows if isinstance(body, dict)}


def _people(session: Session, company_id: UUID) -> dict[UUID, tuple[PersonKind, str | None, bool]]:
    leased = exists().where(LeaseParty.company_id == company_id, LeaseParty.person_id == Person.id)
    rows = session.execute(select(Person.id, Person.kind, Person.trade, leased).where(Person.company_id == company_id))
    return {pid: (kind, trade, bool(is_party)) for pid, kind, trade, is_party in rows}


@dataclass(frozen=True)
class _Loaded:
    """Everything read once for the whole company."""

    messages: dict[UUID, list[_Msg]]
    understood: dict[UUID, dict[str, Any]]
    writers: dict[UUID, UUID]
    people: dict[UUID, tuple[PersonKind, str | None, bool]]
    replies: dict[UUID, _Replies]
    sent: dict[UUID, datetime]


def _shown(rows: list[_Msg]) -> tuple[_Msg, list[_Msg]]:
    """The message a thread is named after (the newest incoming one) and all incoming ones."""
    inbound = [m for m in rows if m.direction != Direction.outbound]
    return (inbound[-1] if inbound else rows[0]), inbound


def _load(session: Session, company_id: UUID, messages: dict[UUID, list[_Msg]]) -> _Loaded:
    shown = {case_id: _shown(rows) for case_id, rows in messages.items()}
    wanted = {m.id for m, _ in shown.values()} | {rows[-1].id for rows in messages.values()}
    return _Loaded(
        messages=messages,
        understood=_understandings(session, company_id, wanted),
        writers=sender_person_ids(session, company_id, [m for m, inbound in shown.values() if inbound]),
        people=_people(session, company_id),
        replies=_replies_by_case(session, company_id),
        sent=_sent_at_by_case(session, company_id),
    )


def _label(loaded: _Loaded, rows: list[_Msg], primary_person_id: UUID | None) -> SenderLabel:
    sender, inbound = _shown(rows)
    person_id = loaded.writers.get(sender.id) if inbound else primary_person_id
    kind, trade, leased = loaded.people.get(person_id, (None, None, False)) if person_id else (None, None, False)
    return thread_label(
        person_kind=kind, trade=trade, is_lease_party=leased, sender=sender.sender_identity,
        all_senders=[m.sender_identity for m in rows], understanding=loaded.understood.get(sender.id, {}),
        meta=sender.meta,
    )  # fmt: skip


def _facts_of(loaded: _Loaded, case: Any) -> ThreadFacts:
    rows = loaded.messages[case.id]
    latest, reply = rows[-1], loaded.replies.get(case.id) or _Replies()
    inbound = _shown(rows)[1]
    replied_at = loaded.sent.get(case.id)
    last_from_owner = latest.direction is Direction.outbound or (
        replied_at is not None and replied_at >= latest.sent_at
    )
    needs = loaded.understood.get(latest.id, {}).get("requires_reply")
    status = thread_status(
        StatusFacts(
            state=case.state,
            pending_reply=reply.waiting_draft(),
            decided=newest_decision([(s, at) for _, s, at in reply.approvals]),
            pending_action=reply.pending_action,
            requires_reply=needs if isinstance(needs, bool) else None,
            last_from_owner=last_from_owner,
            last_inbound_at=inbound[-1].sent_at if inbound else None,
        )
    )
    read = is_read(
        last_read_at=case.last_read_at, last_activity_at=latest.sent_at, last_from_owner=last_from_owner,
        closed=case.state in DONE_STATES,
    )  # fmt: skip
    label = _label(loaded, rows, case.primary_person_id)
    return ThreadFacts(
        case_id=case.id, category=case.category.value, urgency=case.urgency.value, status=status, is_read=read,
        activity_at=latest.sent_at, snoozed_until=case.snoozed_until, channel=latest.channel.value,
        who=label.kind.value, audience=label.audience,
    )  # fmt: skip


def load_thread_facts(session: Session, company_id: UUID) -> list[ThreadFacts]:
    """Every thread of the company. Cases without a readable message are not threads."""
    cases = session.execute(
        select(
            Case.id, Case.category, Case.urgency, Case.state, Case.snoozed_until, Case.last_read_at,
            Case.primary_person_id,
        ).where(Case.company_id == company_id)
    ).all()  # fmt: skip
    messages = _messages_by_case(session, company_id)
    if not messages:
        return []
    loaded = _load(session, company_id, messages)
    return [_facts_of(loaded, case) for case in cases if messages.get(case.id)]
