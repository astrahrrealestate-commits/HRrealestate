"""One answer per rent question on every screen (QA 2026-12-01, items 4, 6 and 7).

Dorpsstraat 54 H: the outgoing tenant's lease ends 15-12, the incoming tenant's starts 16-12 with a higher rent.
Both are invoiced for December. Each screen must still show each tenant's own lease, own rent and own phase.
"""

from datetime import date
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.api.properties.routes import _item_from_batch as unit_item
from app.api.properties.routes import _load_units_batch
from app.api.tenants.routes import _item_from_batch as tenant_item
from app.api.tenants.routes import _load_tenants_batch
from app.context.rent_view import arrears_totals, lease_phase
from app.db.enums import PersonKind
from app.db.models import Company, Lease, LeaseParty, Person, TenantRentPayment, Unit
from app.directory.brixx.unit_facts import UnitFacts

pytestmark = pytest.mark.integration
TODAY = date(2026, 12, 2)
NOV, DEC = date(2026, 11, 1), date(2026, 12, 1)


def _person(db: Session, company: Company, name: str) -> Person:
    person = Person(company_id=company.id, kind=PersonKind.tenant, display_name=name, valid_from=date(2025, 1, 1))
    db.add(person)
    db.flush()
    return person


def _lease(db: Session, company: Company, unit: Unit, person: Person, start: date, end: date | None, ref: str) -> Lease:
    lease = Lease(company_id=company.id, unit_id=unit.id, valid_from=start, valid_to=end, brixx_ref=ref)
    db.add(lease)
    db.flush()
    db.add(LeaseParty(company_id=company.id, lease_id=lease.id, person_id=person.id, role="tenant"))
    return lease


def _row(db: Session, company: Company, lease: Lease, person: Person, month: date, cents: int, **kw: Any) -> None:
    values: dict[str, Any] = {
        "invoice_number": f"F-{month:%Y%m}-{cents}", "due_date": month, "amount_paid_cents": 0, "status": "pending",
        "overdue_days": 0, **kw,
    }  # fmt: skip
    db.add(
        TenantRentPayment(
            company_id=company.id, tenant_id=person.id, unit_id=lease.unit_id, lease_id=lease.id,
            billing_month=month, contract_rent_cents=cents, **values,
        )
    )  # fmt: skip


@pytest.fixture
def handover(db: Session, company: Company) -> dict[str, Any]:
    unit = Unit(
        company_id=company.id, label="Dorpsstraat 54 H", address="Dorpsstraat 54 H", valid_from=date(2020, 1, 1)
    )
    db.add(unit)
    db.flush()
    old, new = _person(db, company, "Oud Huurder"), _person(db, company, "Nieuw Huurder")
    old_lease = _lease(db, company, unit, old, date(2025, 1, 1), date(2026, 12, 15), "10:1")
    new_lease = _lease(db, company, unit, new, date(2026, 12, 16), None, "11:1")
    _row(db, company, old_lease, old, NOV, 157435, status="paid", amount_paid_cents=157435)
    _row(db, company, new_lease, new, DEC, 238692)
    db.flush()
    return {"unit": unit, "old": old, "new": new, "old_lease": old_lease, "new_lease": new_lease, "company": company}


def test_a_unit_shows_the_rent_of_its_own_current_lease_not_the_incoming_tenants(
    db: Session, handover: dict[str, Any]
) -> None:
    unit, company = handover["unit"], handover["company"]
    batch = _load_units_batch(db, company.id, [unit.id], TODAY)
    item = unit_item(unit, TODAY, UnitFacts(), batch)
    assert item.currentTenant == "Oud Huurder"
    assert item.monthlyRentEur == 1574.35


def test_contract_rent_lines_beat_an_invoice_total(db: Session, handover: dict[str, Any]) -> None:
    unit, company = handover["unit"], handover["company"]
    batch = _load_units_batch(db, company.id, [unit.id], TODAY)
    facts = UnitFacts(rent_eur={10: 1500.0})
    assert unit_item(unit, TODAY, facts, batch).monthlyRentEur == 1500.0


def test_tenants_see_their_own_lease_rent_and_phase(db: Session, handover: dict[str, Any]) -> None:
    company, old, new = handover["company"], handover["old"], handover["new"]
    batch = _load_tenants_batch(db, company.id, [old.id, new.id], TODAY)
    old_item = tenant_item(old, TODAY, UnitFacts(), batch)
    new_item = tenant_item(new, TODAY, UnitFacts(), batch)
    assert (old_item.status, old_item.monthlyRentEur) == ("ending_soon", 1574.35)
    assert (new_item.status, new_item.monthlyRentEur) == ("upcoming", 2386.92)
    assert new_item.leaseStart == "16-12-2026"


@pytest.mark.parametrize(
    ("start", "end", "phase"),
    [
        (date(2026, 12, 16), None, "upcoming"),
        (date(2027, 1, 4), date(2028, 1, 3), "upcoming"),
        (date(2025, 1, 1), None, "active"),
        (date(2025, 1, 1), date(2026, 12, 15), "ending_soon"),
        (date(2025, 1, 1), date(2027, 6, 1), "active"),
        (date(2025, 1, 1), date(2026, 12, 1), "ended"),
        (date(2026, 12, 2), None, "active"),
    ],
)
def test_lease_phase(start: date, end: date | None, phase: str) -> None:
    assert lease_phase(start, end, TODAY) == phase


def test_a_tenant_with_an_overdue_month_is_overdue_on_every_screen(db: Session, company: Company) -> None:
    unit = Unit(company_id=company.id, label="Teststraat 1", address="Teststraat 1", valid_from=date(2020, 1, 1))
    db.add(unit)
    db.flush()
    late, fine = _person(db, company, "Te Laat"), _person(db, company, "Op Tijd")
    late_lease = _lease(db, company, unit, late, date(2025, 1, 1), None, "20:1")
    fine_lease = _lease(db, company, unit, fine, date(2025, 1, 1), None, "21:1")
    _row(db, company, late_lease, late, NOV, 100000, status="overdue", overdue_days=32)  # unpaid since November
    _row(db, company, late_lease, late, DEC, 100000)  # December is not yet due
    _row(db, company, fine_lease, fine, DEC, 90000, status="paid", amount_paid_cents=90000)
    db.flush()
    totals = arrears_totals(db, company.id, TODAY)
    assert (totals.owed_cents, totals.tenants, totals.invoices) == (100000, 1, 1)
    batch = _load_tenants_batch(db, company.id, [late.id, fine.id], TODAY)
    assert tenant_item(late, TODAY, UnitFacts(), batch).rentStatus == "overdue"
    assert tenant_item(late, TODAY, UnitFacts(), batch).overdueDays == 32
    assert tenant_item(fine, TODAY, UnitFacts(), batch).rentStatus == "up_to_date"


def test_the_attention_list_and_the_pulse_count_the_same_overdue_tenants(db: Session, company: Company) -> None:
    from app.api.dashboard.attention import Viewer, rent_items

    unit = Unit(company_id=company.id, label="Teststraat 2", address="Teststraat 2", valid_from=date(2020, 1, 1))
    db.add(unit)
    db.flush()
    people = [_person(db, company, f"Huurder {i}") for i in range(3)]
    for i, person in enumerate(people):
        lease = _lease(db, company, unit, person, date(2025, 1, 1), None, f"3{i}:1")
        if i < 2:  # two tenants are behind, one of them for two months
            _row(db, company, lease, person, NOV, 50000, status="overdue", overdue_days=32)
        if i == 0:
            _row(db, company, lease, person, date(2026, 10, 1), 50000, status="overdue", overdue_days=62)
        _row(db, company, lease, person, DEC, 50000)
    db.flush()
    totals = arrears_totals(db, company.id, TODAY)
    items = rent_items(db, company.id, Viewer(money=True, inbox=True))
    assert (totals.tenants, totals.owed_cents, totals.invoices) == (2, 150000, 3)
    assert len(items) == totals.tenants
    assert totals.open_cents == 150000 + 3 * 50000  # three overdue invoices plus three December invoices


def test_contacts_show_the_lease_in_force_and_never_call_a_future_lease_active(
    db: Session, handover: dict[str, Any]
) -> None:
    from app.api.contacts.directory import _contact, _Identities, _tenancies

    old, new = handover["old"], handover["new"]
    found = _tenancies(db, handover["company"].id, [old.id, new.id], TODAY)
    old_status = _contact(old, _Identities(), found[old.id], 0, UnitFacts()).status
    new_status = _contact(new, _Identities(), found[new.id], 0, UnitFacts()).status
    assert (old_status, new_status) == ("ending_soon", "upcoming")


def test_a_tenant_with_two_leases_is_shown_the_one_in_force(db: Session, company: Company) -> None:
    from app.api.contacts.directory import _tenancies

    unit = Unit(company_id=company.id, label="Teststraat 4", address="Teststraat 4", valid_from=date(2020, 1, 1))
    other = Unit(company_id=company.id, label="Teststraat 5", address="Teststraat 5", valid_from=date(2020, 1, 1))
    db.add_all([unit, other])
    db.flush()
    person = _person(db, company, "Verhuizer")
    _lease(db, company, unit, person, date(2025, 1, 1), None, "50:1")  # lives here now
    _lease(db, company, other, person, date(2027, 1, 4), None, "51:1")  # a second lease that starts next year
    db.flush()
    assert _tenancies(db, company.id, [person.id], TODAY)[person.id].unit == "Teststraat 4"
