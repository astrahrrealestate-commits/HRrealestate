"""Tenants REST API Routes.

Feeds the tenant directory (contact details, unit, lease dates) to the Next.js frontend from the company's own
directory tables. Rent amounts and payment status are not stored there yet, so the rent is 0.0 and the status is
`unknown` rather than a guess; arrears arrive with the BRIXX rent mirror.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api.deps import get_engine
from app.api.v1.access import require_section
from app.api.v1.auth import Principal, require_session
from app.context.rent_view import NO_LEASE, Arrears, arrears_by_lease, current_rent_by_lease, lease_phase, lease_rank
from app.contracts import Channel
from app.db.enums import PersonKind
from app.db.models import ChannelIdentity, Lease, LeaseParty, Person, Unit
from app.db.models.finance import TenantRentPayment
from app.directory.brixx.unit_facts import UnitFacts, unit_facts

router = APIRouter(
    prefix="/api/tenants",
    tags=["tenants"],
    dependencies=[Depends(require_section("tenants", also_read=("reports", "dashboard")))],
)

RENT_UNKNOWN = "unknown"


class TenantItem(BaseModel):
    """Single tenant record with active lease and contact details."""

    id: str
    name: str
    phone: str
    email: str
    secondary_phones: list[str] = Field(default_factory=list, alias="secondaryPhones")
    secondary_emails: list[str] = Field(default_factory=list, alias="secondaryEmails")
    unitLabel: str
    leaseStart: str
    leaseEnd: str
    status: str = Field(default="active", description="upcoming | active | ending_soon | ended | no_lease")
    monthlyRentEur: float
    rentStatus: str = Field(description="up_to_date, grace_period, overdue, or unknown when no rent data is mirrored")
    overdueDays: int = 0


class TenantsResponse(BaseModel):
    """List of active tenants and portfolio rent statistics."""

    totalTenants: int
    overdueCount: int
    tenants: list[TenantItem]


def _without_contact(tenant: TenantItem) -> TenantItem:
    """What Reports and Dashboard see: the rent roll, not the tenant's phone and email (ADR 0012)."""
    return tenant.model_copy(update={"phone": "", "email": ""})


@dataclass(frozen=True)
class _LeaseRow:
    unit_label: str
    start: date | None
    end: date | None
    ref: str | None
    lease_id: UUID


@dataclass(frozen=True)
class _TenantsBatch:
    lease_by_person: dict[UUID, _LeaseRow]
    identities_by_person: dict[UUID, list[tuple[Channel, str]]]
    rent_by_lease: dict[UUID, TenantRentPayment]
    arrears_by_lease: dict[UUID, Arrears]


def _lease_by_person(session: Session, company_id: UUID, person_ids: list[UUID], today: date) -> dict[UUID, _LeaseRow]:
    """The lease shown for a person: the one in force, else the next to start, else the one that ended last."""
    rows = session.execute(
        select(LeaseParty.person_id, Unit.label, Lease.valid_from, Lease.valid_to, Lease.brixx_ref, Lease.id)
        .select_from(LeaseParty)
        .join(Lease, Lease.id == LeaseParty.lease_id)
        .join(Unit, Unit.id == Lease.unit_id)
        .where(LeaseParty.company_id == company_id, LeaseParty.person_id.in_(person_ids))
    ).all()
    chosen: dict[UUID, _LeaseRow] = {}
    for pid, label, start, end, ref, lease_id in sorted(rows, key=lambda r: lease_rank(r[2], r[3], today)):
        chosen.setdefault(pid, _LeaseRow(label, start, end, ref, lease_id))
    return chosen


def _load_tenants_batch(session: Session, company_id: UUID, person_ids: list[UUID], today: date) -> _TenantsBatch:
    if not person_ids:
        return _TenantsBatch({}, {}, {}, {})
    leases = _lease_by_person(session, company_id, person_ids, today)
    lease_ids = [row.lease_id for row in leases.values()]

    identities_by_person: dict[UUID, list[tuple[Channel, str]]] = defaultdict(list)
    for pid, ch, ident in session.execute(
        select(ChannelIdentity.person_id, ChannelIdentity.channel, ChannelIdentity.identity)
        .where(
            ChannelIdentity.company_id == company_id,
            ChannelIdentity.person_id.in_(person_ids),
            ChannelIdentity.valid_to.is_(None),
        )
        .order_by(ChannelIdentity.valid_from.asc().nulls_last(), ChannelIdentity.id.asc())
    ).all():
        identities_by_person[pid].append((ch, ident))

    return _TenantsBatch(
        lease_by_person=leases,
        identities_by_person=identities_by_person,
        rent_by_lease=current_rent_by_lease(session, company_id, lease_ids, today),
        arrears_by_lease=arrears_by_lease(session, company_id, lease_ids),
    )


def _rent_of(row: _LeaseRow | None, facts: UnitFacts, batch: _TenantsBatch) -> tuple[float, str, int]:
    """(monthly rent, rent status, oldest overdue days) of the person's own lease: the contract's rent lines in BRIXX
    first, else that lease's own newest invoice; overdue when any month of it is overdue."""
    if row is None:
        return 0.0, RENT_UNKNOWN, 0
    record = batch.rent_by_lease.get(row.lease_id)
    owed = batch.arrears_by_lease.get(row.lease_id)
    rent = facts.for_lease(row.ref)[0] or (record.contract_rent_cents / 100.0 if record is not None else 0.0)
    if owed is not None:
        return rent, "overdue", owed.oldest_days
    return rent, (RENT_UNKNOWN if record is None else "up_to_date"), 0


def _item_from_batch(person: Person, today: date, facts: UnitFacts, batch: _TenantsBatch) -> TenantItem:
    row = batch.lease_by_person.get(person.id)
    identities = batch.identities_by_person.get(person.id, ())
    monthly_rent, rent_status, overdue_days = _rent_of(row, facts, batch)

    emails = [ident for ch, ident in identities if ch == Channel.gmail]
    phones = [ident for ch, ident in identities if ch == Channel.whatsapp]
    primary_email = emails[0] if emails else ""
    secondary_emails = [e for e in emails[1:] if e != primary_email]
    primary_phone = phones[0] if phones else ""
    secondary_phones = [p for p in phones[1:] if p != primary_phone]

    start, end = (row.start, row.end) if row is not None else (None, None)
    return TenantItem(
        id=str(person.id),
        name=person.display_name,
        phone=primary_phone,
        email=primary_email,
        secondaryPhones=secondary_phones,
        secondaryEmails=secondary_emails,
        unitLabel=row.unit_label if row is not None else "",
        leaseStart=f"{start:%d-%m-%Y}" if start else "",
        leaseEnd=f"{end:%d-%m-%Y}" if end else "",
        status=lease_phase(start, end, today) if row is not None else NO_LEASE,
        monthlyRentEur=monthly_rent,
        rentStatus=rent_status,
        overdueDays=overdue_days,
    )


def _item(session: Session, person: Person, today: date, facts: UnitFacts) -> TenantItem:
    batch = _load_tenants_batch(session, person.company_id, [person.id], today)
    return _item_from_batch(person, today, facts, batch)


@router.get(
    "",
    response_model=TenantsResponse,
    summary="Get Active Tenant Directory",
    description="The company's tenants with contact details, unit and lease dates. Rent status is `unknown` for now.",
)
def get_tenants(
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
    rent_status: str = Query(default="all", description="all, up_to_date, grace_period, overdue, unknown"),
    lease_status: str = Query(default="all", description="all, upcoming, active, ending_soon, ended, no_lease"),
) -> TenantsResponse:
    today = datetime.now(UTC).date()
    with Session(engine) as session:
        people = [
            p
            for p in session.scalars(
                select(Person)
                .where(Person.company_id == principal.company_id, Person.kind == PersonKind.tenant)
                .order_by(Person.display_name.asc())
            ).all()
            if p.display_name and "@" not in p.display_name
        ]
        facts = unit_facts(session, principal.company_id, today)
        batch = _load_tenants_batch(session, principal.company_id, [p.id for p in people], today)
        items = [_item_from_batch(p, today, facts, batch) for p in people]
    if not principal.access.can("tenants"):
        items = [_without_contact(t) for t in items]
    shown = items
    if rent_status != "all":
        shown = [t for t in shown if t.rentStatus == rent_status]
    if lease_status != "all":
        if lease_status == "active":
            shown = [t for t in shown if t.status in ("active", "ending_soon")]
        else:
            shown = [t for t in shown if t.status == lease_status]
    return TenantsResponse(
        totalTenants=len(items), overdueCount=sum(t.rentStatus == "overdue" for t in items), tenants=shown
    )


@router.get(
    "/{tenant_id}",
    response_model=TenantItem,
    summary="Get Specific Tenant Profile",
    description="One of the company's tenants with contact details, unit and lease dates.",
)
def get_tenant_details(
    tenant_id: str,
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> TenantItem:
    try:
        wanted = UUID(tenant_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Tenant not found") from None
    with Session(engine) as session:
        person = session.scalars(
            select(Person).where(
                Person.id == wanted, Person.company_id == principal.company_id, Person.kind == PersonKind.tenant
            )
        ).first()
        if person is None:
            raise HTTPException(status_code=404, detail="Tenant not found")
        today = datetime.now(UTC).date()
        item = _item(session, person, today, unit_facts(session, principal.company_id, today))
    return item if principal.access.can("tenants") else _without_contact(item)
