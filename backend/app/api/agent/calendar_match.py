"""The case a booking is filed on. The property and person it names are found by `pipeline.named_records`."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import CaseState
from app.db.models import Case, Unit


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
