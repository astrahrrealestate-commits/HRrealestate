"""Case persistence: create, link messages (once), thread lookup, open candidates, summary CAS, state transitions.

Every function takes `company_id` (invariant 4) and flushes; the caller owns the transaction.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, exists, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.channels.gmail.forward import FORWARD_MARKERS
from app.context.person_profile import refresh_profile_deterministic
from app.contracts import ActionType, CaseState, Category, Channel, Direction, Urgency, assert_transition
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.enums import ActionStatus, ApprovalStatus, CaseEventKind, LinkMethod
from app.db.models import ActionRow, Approval, Case, CaseEvent, CaseLink, Lease, LeaseParty, MessageRow

WHATSAPP_THREAD_WINDOW = timedelta(hours=72)
OPEN_STATES = (CaseState.open, CaseState.waiting_on_owner, CaseState.waiting_on_third_party)
log = get_logger(__name__)


@dataclass(frozen=True)
class CaseCandidate:
    case_id: UUID
    category: Category
    summary: str
    last_message_at: datetime | None


def get_case(session: Session, company_id: UUID, case_id: UUID) -> Case:
    case = session.scalar(select(Case).where(Case.id == case_id, Case.company_id == company_id))
    if case is None:
        raise NotFoundError(f"case {case_id} not found")
    return case


def create_case(
    session: Session,
    company_id: UUID,
    person_id: UUID | None,
    category: Category,
    urgency: Urgency,
    brixx_ref: str | None = None,
) -> UUID:
    unit_id = None
    lease_id = None
    if person_id:
        lease = session.scalars(
            select(Lease)
            .join(LeaseParty, LeaseParty.lease_id == Lease.id)
            .where(
                LeaseParty.person_id == person_id,
                LeaseParty.company_id == company_id,
                Lease.company_id == company_id,
            )
            # The current lease first (a tenant can have ended ones, or one per unit of a contract); every lease of
            # one mapper run shares created_at, so it never decides.
            .order_by(Lease.valid_to.is_(None).desc(), Lease.valid_to.desc(), Lease.valid_from.desc(), Lease.id.desc())
            .limit(1)
        ).first()
        if lease:
            unit_id = lease.unit_id
            lease_id = lease.id

    # If this is maintenance and no brixx_ref was explicitly passed, check if the unit has an open BRIXX ticket
    if category == Category.maintenance and not brixx_ref and unit_id:
        from app.db.models import Unit

        unit_row = session.get(Unit, unit_id)
        if unit_row and unit_row.brixx_ref and str(unit_row.brixx_ref).isdigit():
            try:
                sub_id = int(unit_row.brixx_ref)
                query = text(
                    """
                    SELECT t.tst_ticketid
                    FROM brixx.tst_ticket t
                    WHERE t.company_id = :cid
                      AND t.prg_subobjectid = :sub_id
                      AND coalesce(t.indverwijderd, 0) = 0
                      AND t._deleted_at IS NULL
                      AND t.datumgesloten IS NULL
                      AND NOT (upper(coalesce(t.dmticketstatus, '')) ~ '(AFGEHANDELD|GESLOTEN|AFGEROND|GEANNULEERD)')
                    ORDER BY t.newdatetime DESC
                    LIMIT 1
                    """
                )
                tid = session.execute(query, {"cid": company_id, "sub_id": sub_id}).scalar()
                if tid:
                    brixx_ref = str(tid)
            except Exception as exc:
                log.debug("failed to look up brixx ticket for unit %s: %s", unit_id, exc)

    case = Case(
        company_id=company_id,
        primary_person_id=person_id,
        category=category,
        urgency=urgency,
        unit_id=unit_id,
        lease_id=lease_id,
        brixx_ref=brixx_ref,
    )
    session.add(case)
    session.flush()
    return case.id


def case_of_message(session: Session, company_id: UUID, message_id: UUID) -> UUID | None:
    return session.scalar(
        select(CaseLink.case_id).where(CaseLink.company_id == company_id, CaseLink.message_id == message_id)
    )


def link_message(
    session: Session, company_id: UUID, case_id: UUID, message_id: UUID, method: LinkMethod, confidence: float | None
) -> bool:
    """Link once (unique message_id). Returns True when this call created the link (and its audit event)."""
    inserted = session.execute(
        insert(CaseLink)
        .values(company_id=company_id, case_id=case_id, message_id=message_id, method=method, confidence=confidence)
        .on_conflict_do_nothing(index_elements=["message_id"])
        .returning(CaseLink.id)
    ).scalar()
    if inserted is not None:
        session.add(
            CaseEvent(
                company_id=company_id, case_id=case_id, kind=CaseEventKind.link, note=method.value, actor="system"
            )
        )
        session.flush()
    return inserted is not None


_MSG_ID_TOKEN = re.compile(r"<[^<>\s]+>")
_FWD_SUBJECT = re.compile(r"^\s*(?:fwd?|wg|doorgestuurd)\s*:", re.IGNORECASE)


def _is_forward(message: MessageRow) -> bool:
    """A forwarded email starts a new thread even when Gmail copies the original Message-ID into In-Reply-To."""
    meta = message.meta if isinstance(message.meta, dict) else {}
    if meta.get("forwarded_by"):
        return True
    subject = str(meta.get("subject") or "")
    if _FWD_SUBJECT.match(subject):
        return True
    body = str(meta.get("full_text") or message.text or "")
    return bool(FORWARD_MARKERS.search(body))


def _rfc_reply_ids(meta: dict[str, object] | None) -> list[str]:
    if not isinstance(meta, dict):
        return []
    raw = " ".join(str(v) for v in (meta.get("in_reply_to"), meta.get("references")) if v)
    return list(dict.fromkeys(_MSG_ID_TOKEN.findall(raw)))


def thread_case(session: Session, company_id: UUID, message: MessageRow) -> UUID | None:
    """The open case already holding this thread. WhatsApp "threads" are the counterpart, so only recent messages
    (72 h) count; Gmail thread ids (and RFC In-Reply-To/References fallback for non-forwarded replies) are real
    threads and count regardless of age."""
    if message.thread_ref:
        query = (
            select(CaseLink.case_id)
            .join(MessageRow, MessageRow.id == CaseLink.message_id)
            .join(Case, Case.id == CaseLink.case_id)
            .where(
                CaseLink.company_id == company_id,
                MessageRow.channel == message.channel,
                MessageRow.thread_ref == message.thread_ref,
                MessageRow.id != message.id,
                Case.state.in_(OPEN_STATES),
            )
            .order_by(MessageRow.sent_at.desc())
            .limit(1)
        )
        if message.channel is Channel.whatsapp:
            query = query.where(MessageRow.sent_at >= message.sent_at - WHATSAPP_THREAD_WINDOW)
        found = session.scalar(query)
        if found is not None:
            return found
    if message.channel is Channel.gmail and not _is_forward(message) and (ref_ids := _rfc_reply_ids(message.meta)):
        return session.scalar(
            select(CaseLink.case_id)
            .join(MessageRow, MessageRow.id == CaseLink.message_id)
            .join(Case, Case.id == CaseLink.case_id)
            .where(
                CaseLink.company_id == company_id,
                MessageRow.channel == Channel.gmail,
                MessageRow.meta["message_id"].astext.in_(ref_ids),
                MessageRow.id != message.id,
                Case.state.in_(OPEN_STATES),
            )
            .order_by(MessageRow.sent_at.desc())
            .limit(1)
        )
    return None


def no_other_channel_messages(company_id: UUID, channel: Channel) -> ColumnElement[bool]:
    """Clause matching cases that do not already hold linked messages on a different channel."""
    return ~exists(
        select(CaseLink.id)
        .join(MessageRow, MessageRow.id == CaseLink.message_id)
        .where(
            CaseLink.company_id == company_id,
            CaseLink.case_id == Case.id,
            MessageRow.company_id == company_id,
            MessageRow.channel != channel,
        )
    )


def open_candidates(
    session: Session, company_id: UUID, person_id: UUID, *, channel: Channel | None = None
) -> list[CaseCandidate]:
    last = (
        select(CaseLink.case_id, func.max(MessageRow.sent_at).label("last_at"))
        .join(MessageRow, MessageRow.id == CaseLink.message_id)
        .where(CaseLink.company_id == company_id)
        .group_by(CaseLink.case_id)
        .subquery()
    )
    filters = [
        Case.company_id == company_id,
        Case.primary_person_id == person_id,
        Case.state.in_(OPEN_STATES),
    ]
    if channel is not None:
        filters.append(no_other_channel_messages(company_id, channel))
    rows = session.execute(
        select(Case.id, Case.category, Case.summary, last.c.last_at)
        .outerjoin(last, last.c.case_id == Case.id)
        .where(*filters)
        .order_by(last.c.last_at.desc().nulls_last())
    ).all()
    return [CaseCandidate(r[0], r[1], r[2], r[3]) for r in rows]


def update_summary(session: Session, company_id: UUID, case_id: UUID, summary: str, *, expected_version: int) -> bool:
    """Compare-and-swap on `summary_version`: a stale writer (replayed step, concurrent message) loses."""
    result = session.execute(
        update(Case)
        .where(Case.id == case_id, Case.company_id == company_id, Case.summary_version == expected_version)
        .values(summary=summary, summary_version=expected_version + 1)
    )
    session.expire_all()
    return bool(result.rowcount)  # type: ignore[attr-defined]  # CursorResult of an UPDATE


def transition(session: Session, company_id: UUID, case_id: UUID, new_state: CaseState, *, actor: str) -> None:
    case = get_case(session, company_id, case_id)
    if case.state is new_state:
        return
    assert_transition(case.state, new_state)
    session.add(
        CaseEvent(
            company_id=company_id, case_id=case_id, kind=CaseEventKind.state_change,
            from_state=case.state, to_state=new_state, actor=actor,
        )
    )  # fmt: skip
    case.state = new_state
    if new_state in (CaseState.resolved, CaseState.closed):
        case.resolved_at = case.resolved_at or func.now()
        if case.primary_person_id is not None:
            refresh_profile_deterministic(session, company_id, case.primary_person_id)
    session.flush()


def link_thread_outbound(session: Session, company_id: UUID, case_id: UUID, message: MessageRow) -> list[UUID]:
    """Reloaded history: our own sent mail was stored before its thread had a case, so it joins the case of the mail it
    stands with. Returns the messages linked now; a repeat links nothing."""
    if message.channel is not Channel.gmail or not message.thread_ref:
        return []
    linked = select(CaseLink.id).where(CaseLink.company_id == company_id, CaseLink.message_id == MessageRow.id)
    found = session.scalars(
        select(MessageRow.id)
        .where(
            MessageRow.company_id == company_id,
            MessageRow.channel == Channel.gmail,
            MessageRow.thread_ref == message.thread_ref,
            MessageRow.direction == Direction.outbound,
            ~linked.exists(),
        )
        .order_by(MessageRow.sent_at, MessageRow.id)
    ).all()
    return [m for m in found if link_message(session, company_id, case_id, m, LinkMethod.thread, 1.0)]


def expire_pending_reply_drafts(
    session: Session,
    company_id: UUID,
    case_id: UUID,
    *,
    before: datetime | None = None,
) -> int:
    """Expire pending draft approvals on `case_id` (e.g. owner replied straight in Gmail or closed the case)."""
    return len(expire_pending_reply_draft_ids(session, company_id, case_id, before=before))


def expire_pending_reply_draft_ids(
    session: Session,
    company_id: UUID,
    case_id: UUID,
    *,
    before: datetime | None = None,
) -> list[UUID]:
    """Like `expire_pending_reply_drafts`, returning the approvals expired so a caller can restore them."""
    action_ids = list(
        session.scalars(
            select(ActionRow.id).where(
                ActionRow.company_id == company_id,
                ActionRow.case_id == case_id,
                ActionRow.type.in_([ActionType.reply_draft, ActionType.request_contractor]),
            )
        ).all()
    )
    if not action_ids:
        return []
    stmt = (
        update(Approval)
        .where(
            Approval.company_id == company_id,
            Approval.action_id.in_(action_ids),
            Approval.status == ApprovalStatus.pending,
        )
        .values(status=ApprovalStatus.expired)
    )
    if before is not None:
        stmt = stmt.where(Approval.created_at <= before)
    rows = session.execute(stmt.returning(Approval.id, Approval.action_id)).all()
    _supersede(session, company_id, [action_id for _, action_id in rows])
    return [approval_id for approval_id, _ in rows]


def _supersede(session: Session, company_id: UUID, action_ids: list[UUID]) -> None:
    """Only the actions whose card expired: another pending card of the case stays live."""
    from app.pipeline import work_repo

    if not action_ids:
        return
    for action_id in action_ids:
        work_repo.close_action_tasks(session, company_id, action_id)  # its "approve this" task goes with the card
    session.execute(
        update(ActionRow)
        .where(
            ActionRow.company_id == company_id,
            ActionRow.id.in_(action_ids),
            ActionRow.status == ActionStatus.pending_approval,
        )
        .values(status=ActionStatus.superseded)
    )
    session.flush()


def expire_card(session: Session, company_id: UUID, action_id: UUID, *, draft_version: int | None = None) -> None:
    """Expire one action's pending card (a chaser or escalation that was answered or replaced). With `draft_version`,
    only the card of that version: one he edited meanwhile stays."""
    version = [] if draft_version is None else [Approval.draft_version == draft_version]
    expired = session.scalars(
        update(Approval)
        .where(
            Approval.company_id == company_id,
            Approval.action_id == action_id,
            Approval.status == ApprovalStatus.pending,
            *version,
        )
        .values(status=ApprovalStatus.expired)
        .returning(Approval.action_id)
    )
    _supersede(session, company_id, list(expired))


def close_case_pending(session: Session, company_id: UUID, case_id: UUID) -> list[UUID]:
    """Close open waits/promises and expire pending approvals when a case is resolved or marked done. Returns the
    approvals expired."""
    from app.pipeline import work_repo

    work_repo.resolve_case_waits(session, company_id, case_id)
    work_repo.close_case_tasks(session, company_id, case_id, source="promise")
    work_repo.close_case_tasks(session, company_id, case_id, source="reminder")
    return expire_pending_reply_draft_ids(session, company_id, case_id)


def link_outbound_reply(session: Session, message_id: UUID) -> UUID | None:
    """An owner reply sent outside EstateOS (e.g. straight from Gmail) joins the open case holding its thread.
    Expires any older pending draft approvals on that case so Dashboard stays in sync. Idempotent."""
    message = session.get(MessageRow, message_id)
    if message is None or message.direction is not Direction.outbound or not message.thread_ref:
        return None
    case_id = thread_case(session, message.company_id, message)
    if case_id is not None:
        link_message(session, message.company_id, case_id, message.id, LinkMethod.thread, 1.0)
        expire_pending_reply_drafts(session, message.company_id, case_id, before=message.sent_at)
    return case_id
