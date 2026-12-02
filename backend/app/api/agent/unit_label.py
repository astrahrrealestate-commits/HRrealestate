"""The unit a case is about, as a card shows it: known, or empty. A card never invents one ("Portfolio Unit")."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.context.rent_view import in_force
from app.db.models import Case, Lease, LeaseParty, Unit


def case_unit_label(session: Session, case: Case | None, today: date) -> str:
    """The case's own unit (address, else label), else the unit its main person has a lease in force on; `""` when
    neither is known, so the card shows no unit instead of a made-up one."""
    if case is None:
        return ""
    unit: Unit | None = session.get(Unit, case.unit_id) if case.unit_id else None
    if unit is None and case.lease_id is not None:
        lease = session.get(Lease, case.lease_id)
        if lease is not None and in_force(lease.valid_from, lease.valid_to, today):
            unit = session.get(Unit, lease.unit_id)
    if unit is None and case.primary_person_id is not None:
        leases = session.execute(
            select(Lease.valid_from, Lease.valid_to, Unit)
            .join(LeaseParty, LeaseParty.lease_id == Lease.id)
            .join(Unit, Unit.id == Lease.unit_id)
            .where(LeaseParty.company_id == case.company_id, LeaseParty.person_id == case.primary_person_id)
        ).all()
        current = [u for start, end, u in leases if in_force(start, end, today)]
        unit = current[0] if len(current) == 1 else None  # two current units is a guess, so none
    return (unit.address or unit.label) if unit is not None else ""
