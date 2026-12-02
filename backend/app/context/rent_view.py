"""One definition of "which lease is in force", "what rent does it pay" and "who is overdue" for every screen.

QA 2026-12-01 found the same facts answered differently on Money, Dashboard, Tenants and Properties: each screen read
`tenant_rent_payments` its own way (the latest row of the unit, of the person, of one month). Here a rent row belongs
to a *lease* (a unit can have an outgoing and an incoming tenant at once), the current row is the newest one up to the
present month, and arrears are every overdue row of every month. A lease that has not started is `upcoming`, never
`active`.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Lease
from app.db.models.finance import TenantRentPayment

UPCOMING, ACTIVE, ENDING_SOON, ENDED = "upcoming", "active", "ending_soon", "ended"
NO_LEASE = "no_lease"  # a person listed as tenant who has no lease at all
ENDING_SOON_DAYS = 90


def in_force(start: date | None, end: date | None, today: date) -> bool:
    """The lease has started and has not ended (an end date of today still counts)."""
    return (start is None or start <= today) and (end is None or end >= today)


def lease_phase(start: date | None, end: date | None, today: date) -> str:
    """`upcoming` before the start, `ended` after the end, `ending_soon` within 90 days of it, else `active`."""
    if start is not None and start > today:
        return UPCOMING
    if end is not None:
        if end < today:
            return ENDED
        if (end - today).days <= ENDING_SOON_DAYS:
            return ENDING_SOON
    return ACTIVE


def lease_rank(start: date | None, end: date | None, today: date) -> tuple[int, int]:
    """Sort key choosing the lease to show for one person or unit: the one in force, then the next to start, then
    the one that ended last."""
    if in_force(start, end, today):
        return 0, 0
    if start is not None and start > today:
        return 1, (start - today).days
    return 2, (today - end).days if end is not None else 0


def current_rent_by_lease(
    session: Session, company_id: UUID, lease_ids: Collection[UUID], today: date
) -> dict[UUID, TenantRentPayment]:
    """Each lease's own newest ledger row up to this month (the ledger holds no later month than it)."""
    if not lease_ids:
        return {}
    rows = session.scalars(
        select(TenantRentPayment)
        .where(
            TenantRentPayment.company_id == company_id,
            TenantRentPayment.lease_id.in_(lease_ids),
            TenantRentPayment.billing_month <= today.replace(day=1),
        )
        .order_by(TenantRentPayment.billing_month.desc())
    )
    found: dict[UUID, TenantRentPayment] = {}
    for row in rows:
        found.setdefault(row.lease_id, row)
    return found


@dataclass(frozen=True)
class Arrears:
    owed_cents: int
    invoices: int
    oldest_days: int


def arrears_by_lease(session: Session, company_id: UUID, lease_ids: Collection[UUID]) -> dict[UUID, Arrears]:
    """What each lease still owes over all months: every overdue invoice, however old."""
    if not lease_ids:
        return {}
    rows = session.execute(
        select(
            TenantRentPayment.lease_id,
            func.sum(TenantRentPayment.contract_rent_cents - TenantRentPayment.amount_paid_cents),
            func.count(),
            func.max(TenantRentPayment.overdue_days),
        )
        .where(
            TenantRentPayment.company_id == company_id,
            TenantRentPayment.lease_id.in_(lease_ids),
            TenantRentPayment.status == "overdue",
        )
        .group_by(TenantRentPayment.lease_id)
    ).all()
    return {lease: Arrears(int(owed or 0), int(count), int(days or 0)) for lease, owed, count, days in rows}


@dataclass(frozen=True)
class ArrearsTotals:
    """The portfolio's arrears: euros still owed, tenants owing, overdue invoices, and the rent not yet paid."""

    owed_cents: int
    tenants: int
    invoices: int
    open_cents: int


def arrears_totals(session: Session, company_id: UUID, today: date) -> ArrearsTotals:
    """Dashboard, Money, Tenants and Properties all read this. Overdue is every overdue row of every month; open rent
    is the unpaid part of every row not settled, up to this month."""
    unpaid = TenantRentPayment.contract_rent_cents - TenantRentPayment.amount_paid_cents
    overdue = TenantRentPayment.status == "overdue"
    owed, tenants, invoices = session.execute(
        select(
            func.coalesce(func.sum(unpaid), 0),
            func.count(func.distinct(TenantRentPayment.tenant_id)),
            func.count(),
        )
        .join(Lease, Lease.id == TenantRentPayment.lease_id)
        .where(TenantRentPayment.company_id == company_id, overdue, Lease.brixx_ref.is_not(None))
    ).one()
    open_cents = session.scalar(
        select(func.coalesce(func.sum(unpaid), 0)).where(
            TenantRentPayment.company_id == company_id,
            TenantRentPayment.status != "paid",
            TenantRentPayment.billing_month <= today.replace(day=1),
        )
    )
    return ArrearsTotals(int(owed), int(tenants), int(invoices), int(open_cents or 0))
