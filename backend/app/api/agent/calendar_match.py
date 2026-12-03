"""The property, person and case a booking names (the plan's `place` and `person`): found in the company's rows by
their words. None or several is for the caller to say: never a guess."""

import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import CaseState
from app.db.enums import PersonKind
from app.db.models import Case, Person, Unit

_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(text.lower()))


def units_matching(session: Session, company_id: UUID, place: str) -> list[Unit]:
    """The units whose address or label holds every word of `place`: "Prinsengracht 99" is never "Prinsengracht 1"."""
    wanted = _tokens(place)
    units = session.scalars(select(Unit).where(Unit.company_id == company_id, Unit.valid_to.is_(None))).all()
    return [u for u in units if wanted and wanted <= _tokens(f"{u.address or ''} {u.label or ''}")]


def open_case_on(session: Session, company_id: UUID, unit: Unit) -> Case | None:
    """The unit's single open case, or None when it has none or several (we do not pick one)."""
    cases = session.scalars(
        select(Case).where(
            Case.company_id == company_id,
            Case.unit_id == unit.id,
            Case.state.notin_([CaseState.resolved, CaseState.closed]),
        )
    ).all()
    return cases[0] if len(cases) == 1 else None


def people_matching(session: Session, company_id: UUID, name: str) -> list[Person]:
    """The classified contacts whose display name holds every word of `name`. An unclassified sender (anyone who
    mailed once, under a name they chose) is never an invitee."""
    wanted = _tokens(name)
    people = session.scalars(select(Person).where(Person.company_id == company_id, Person.valid_to.is_(None))).all()
    named = [p for p in people if wanted and wanted <= _tokens(p.display_name or "")]
    return [p for p in named if p.kind != PersonKind.other]
