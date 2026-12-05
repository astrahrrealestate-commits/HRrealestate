"""The owner named a property or a person (the plan's `place` and `person`): a case step runs only on a case that is
about it. The planner picks the case; this checks the pick against the company's rows, and offers the cases that do
match instead of acting on a neighbour's."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.contracts import ActionType, Intent, PlanStep
from app.core.language import detect_language
from app.db.models import ActionRow, Case, CaseLink, MessageRow
from app.pipeline import case_repo, owner_commands
from app.pipeline.concierge_sanitize import shown_name
from app.pipeline.named_records import people_named, units_matching

CHECKED = frozenset(
    {
        Intent.case_status,
        Intent.draft_reply,
        Intent.show_drafts,
        Intent.chase_now,
        Intent.reschedule_wait,
        Intent.mark_received,
    }
)
MAX_OFFERED = 3
_TEXT = {
    "en": (
        "I don't have “{name}” in your records, so I did nothing.",
        "That case is not about {name}, so I did nothing.",
        " Cases that are:",
        " I see no open case about it.",
    ),
    "nl": (
        "Ik heb “{name}” niet in uw gegevens, dus ik heb niets gedaan.",
        "Die zaak gaat niet over {name}, dus ik heb niets gedaan.",
        " Zaken die er wel over gaan:",
        " Ik zie er geen open zaak over.",
    ),
}


def named_problem(session: Session, company_id: UUID, step: PlanStep, question: str) -> str | None:
    """None when the step's case is about every name the step carries; otherwise what to tell the owner."""
    if step.intent not in CHECKED or step.case_id is None:
        return None
    case = case_repo.get_case(session, company_id, step.case_id)
    language = detect_language(question)
    if step.place:
        units = [u.id for u in units_matching(session, company_id, step.place)]
        if case.unit_id not in units:
            offered = _open_cases(session, company_id, Case.unit_id.in_(units)) if units else None
            return _said(session, step.place, offered, language)
    if step.person:
        return _person_problem(session, company_id, case, step.person, language)
    return None


def _person_problem(session: Session, company_id: UUID, case: Case, name: str, language: str) -> str | None:
    if "@" in name:
        return None if _mentions(session, company_id, case.id, name) else _said(session, name, [], language)
    people = [p.id for p in people_named(session, company_id, name)]
    if people and _involves(session, company_id, case, people):
        return None
    offered = _open_cases(session, company_id, Case.primary_person_id.in_(people)) if people else None
    return _said(session, name, offered, language)


def _involves(session: Session, company_id: UUID, case: Case, people: Sequence[UUID]) -> bool:
    if case.primary_person_id in people:
        return True
    writer = session.scalar(
        select(MessageRow.id)
        .join(CaseLink, CaseLink.message_id == MessageRow.id)
        .where(
            CaseLink.company_id == company_id,
            CaseLink.case_id == case.id,
            MessageRow.company_id == company_id,
            MessageRow.person_id.in_(people),
        )
        .limit(1)
    )
    if writer is not None:
        return True
    asked = session.scalars(
        select(ActionRow.payload).where(
            ActionRow.company_id == company_id,
            ActionRow.case_id == case.id,
            ActionRow.type == ActionType.request_contractor,
        )
    )
    return any(str((payload or {}).get("contractor_person_id")) in {str(p) for p in people} for payload in asked)


def _mentions(session: Session, company_id: UUID, case_id: UUID, address: str) -> bool:
    """The address wrote on the case, is named in it, or is the target of an outbound compose draft on the case."""
    found = session.scalar(
        select(MessageRow.id)
        .join(CaseLink, CaseLink.message_id == MessageRow.id)
        .where(
            CaseLink.company_id == company_id,
            CaseLink.case_id == case_id,
            MessageRow.company_id == company_id,
            or_(
                MessageRow.sender_identity.icontains(address, autoescape=True),
                MessageRow.text.icontains(address, autoescape=True),
            ),
        )
        .limit(1)
    )
    if found is not None:
        return True
    target = address.strip().casefold()
    if not target:
        return False
    payloads = session.scalars(
        select(ActionRow.payload).where(
            ActionRow.company_id == company_id,
            ActionRow.case_id == case_id,
            ActionRow.type == ActionType.reply_draft,
        )
    )
    for payload in payloads:
        if not isinstance(payload, dict):
            continue
        for key in ("compose_to", "suggested_to", "owner_to", "to", "recipient"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip().casefold() == target:
                return True
        for key in ("suggested_cc", "suggested_bcc", "cc", "bcc"):
            vals = payload.get(key)
            if isinstance(vals, list) and any(isinstance(v, str) and v.strip().casefold() == target for v in vals):
                return True
    return False


def _open_cases(session: Session, company_id: UUID, about: object) -> list[Case]:
    query = (
        select(Case)
        .where(Case.company_id == company_id, Case.state.in_(case_repo.OPEN_STATES), about)  # type: ignore[arg-type]
        .order_by(Case.opened_at.desc(), Case.id.desc())
        .limit(MAX_OFFERED)
    )
    return list(session.scalars(query))


def _said(session: Session, name: str, offered: list[Case] | None, language: str) -> str:
    """`offered` None: nothing in the records has that name."""
    unknown, other, theirs, none_open = _TEXT.get(language, _TEXT["en"])
    shown = shown_name(name)
    if offered is None:
        return unknown.format(name=shown)
    if not offered:
        return other.format(name=shown) + none_open
    labels = "\n".join(f"- {shown_name(owner_commands.case_label(session, c))} · {shown}" for c in offered)
    return f"{other.format(name=shown)}{theirs}\n{labels}"
