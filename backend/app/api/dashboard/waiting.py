"""The decisions the briefing reports as waiting: at most one per thread the inbox shows as "need you".

An approval row alone is not a decision he can still take: a thread can hold several, and rows survive on resolved
cases, answered threads and snoozed ones. The thread rules are the inbox's own, so this count never exceeds the
inbox's "need you" number; it is lower when a thread needs him and has no draft waiting.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Row, select
from sqlalchemy.orm import Session

from app.api.inbox.listing import needs_owner
from app.api.inbox.thread_facts import load_thread_facts
from app.db.enums import ApprovalStatus
from app.db.models import ActionRow, Approval, Case, Person

WaitingRow = Row[ActionRow, Case, str]


def waiting_decisions(session: Session, company_id: UUID, *, now: datetime) -> list[WaitingRow]:
    """The newest current pending approval of each thread that needs him, newest first."""
    live = {row.case_id for row in load_thread_facts(session, company_id) if needs_owner(row, now)}
    rows = session.execute(
        select(ActionRow, Case, Person.display_name)
        .join(Approval, (Approval.action_id == ActionRow.id) & (Approval.company_id == company_id))
        .join(Case, (Case.id == ActionRow.case_id) & (Case.company_id == company_id))
        .outerjoin(Person, (Person.id == Case.primary_person_id) & (Person.company_id == company_id))
        .where(
            ActionRow.company_id == company_id,
            Approval.status == ApprovalStatus.pending,
            Approval.draft_version == ActionRow.draft_version,
        )
        .order_by(Approval.created_at.desc(), Approval.id.desc())
    ).all()
    newest: dict[UUID, WaitingRow] = {}
    for row in rows:
        if row[1].id in live:
            newest.setdefault(row[1].id, row)
    return list(newest.values())
