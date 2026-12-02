"""A draft card names the unit it is about, or nothing: never a placeholder (QA 2026-12-01, item 18)."""

from datetime import date

import pytest
from sqlalchemy.orm import Session

from app.api.agent.unit_label import case_unit_label
from app.contracts import Category, Urgency
from app.db.enums import PersonKind
from app.db.models import Case, Company, Lease, LeaseParty, Person, Unit

pytestmark = pytest.mark.integration
TODAY = date(2026, 12, 2)


def _unit(db: Session, company: Company, label: str, address: str | None = None) -> Unit:
    unit = Unit(company_id=company.id, label=label, address=address, valid_from=date(2020, 1, 1))
    db.add(unit)
    db.flush()
    return unit


def _tenant(db: Session, company: Company, unit: Unit, start: date, end: date | None = None) -> Person:
    person = Person(company_id=company.id, kind=PersonKind.tenant, display_name="Huurder", valid_from=start)
    db.add(person)
    db.flush()
    lease = Lease(company_id=company.id, unit_id=unit.id, valid_from=start, valid_to=end)
    db.add(lease)
    db.flush()
    db.add(LeaseParty(company_id=company.id, lease_id=lease.id, person_id=person.id, role="tenant"))
    db.flush()
    return person


def _case(db: Session, company: Company, **kw: object) -> Case:
    case = Case(company_id=company.id, category=Category.finance, urgency=Urgency.normal, summary="x", **kw)
    db.add(case)
    db.flush()
    return case


def test_the_cases_own_unit_wins(db: Session, company: Company) -> None:
    unit = _unit(db, company, "Singel 5-A", "Singel 5-A, Amsterdam")
    other = _unit(db, company, "Prins 9")
    person = _tenant(db, company, other, date(2025, 1, 1))
    case = _case(db, company, unit_id=unit.id, primary_person_id=person.id)
    assert case_unit_label(db, case, TODAY) == "Singel 5-A, Amsterdam"


def test_without_a_case_unit_it_is_the_unit_the_main_person_lives_in(db: Session, company: Company) -> None:
    unit = _unit(db, company, "Henry Dunantweg 7 D")
    person = _tenant(db, company, unit, date(2025, 1, 1))
    assert case_unit_label(db, _case(db, company, primary_person_id=person.id), TODAY) == "Henry Dunantweg 7 D"


def test_a_lease_that_has_not_started_or_has_ended_names_no_unit(db: Session, company: Company) -> None:
    unit = _unit(db, company, "Dorpsstraat 54 H")
    future = _tenant(db, company, unit, date(2026, 12, 16))
    gone = _tenant(db, company, unit, date(2024, 1, 1), date(2025, 6, 30))
    assert case_unit_label(db, _case(db, company, primary_person_id=future.id), TODAY) == ""
    assert case_unit_label(db, _case(db, company, primary_person_id=gone.id), TODAY) == ""


def test_nothing_known_is_empty_not_a_placeholder(db: Session, company: Company) -> None:
    assert case_unit_label(db, _case(db, company), TODAY) == ""
    assert case_unit_label(db, None, TODAY) == ""
