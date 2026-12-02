"""The Money page's numbers all belong to the month it names (QA 2026-12-01, items 3 and 4).

The ledger rows, the headline figures and the trend were read from different months (the page said November and
showed December's scheduled and collected totals). Every figure now comes for one requested month.
"""

from collections.abc import Iterator
from datetime import date
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.api.v1.auth import Principal
from app.core.settings import Settings
from app.db.models import Company, Lease, LeaseParty, Person, Unit
from app.db.models.finance import MonthlyRentSummary, TenantRentPayment
from app.main import create_app
from tests.api_auth import as_owner
from tests.integration.conftest import purge_company

pytestmark = pytest.mark.integration
OCT, NOV, DEC = date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1)


def _summary(s: Session, cid: UUID, month: date, scheduled: int, collected: int, overdue: int, late: int) -> None:
    s.add(
        MonthlyRentSummary(
            company_id=cid, billing_month=month, total_scheduled_rent_cents=scheduled,
            total_collected_rent_cents=collected, total_overdue_rent_cents=overdue, total_tenants_count=2,
            paid_tenants_count=2 - late, overdue_tenants_count=late, collection_rate_pct=50,
        )
    )  # fmt: skip


@pytest.fixture
def money(migrated_engine: Engine, pg_url: str) -> Iterator[TestClient]:
    with Session(migrated_engine) as s:
        company = Company(name="Money months")
        s.add(company)
        s.flush()
        cid = company.id
        unit = Unit(company_id=cid, label="Teststraat 3", address="Teststraat 3", valid_from=date(2020, 1, 1))
        s.add(unit)
        tenants = [Person(company_id=cid, kind="tenant", display_name=n, valid_from=date(2025, 1, 1)) for n in "AB"]
        s.add_all(tenants)
        s.flush()
        for i, person in enumerate(tenants):
            lease = Lease(company_id=cid, unit_id=unit.id, valid_from=date(2025, 1, 1), brixx_ref=f"{40 + i}:1")
            s.add(lease)
            s.flush()
            s.add(LeaseParty(company_id=cid, lease_id=lease.id, person_id=person.id, role="tenant"))
            for month, status, paid in (
                (NOV, "overdue" if i == 0 else "paid", 0 if i == 0 else 100000),
                (DEC, "pending", 0),
            ):
                s.add(
                    TenantRentPayment(
                        company_id=cid, tenant_id=person.id, unit_id=unit.id, lease_id=lease.id, billing_month=month,
                        invoice_number=f"F-{i}-{month:%m}", contract_rent_cents=100000, amount_paid_cents=paid,
                        due_date=month, status=status, overdue_days=30 if status == "overdue" else 0,
                    )
                )  # fmt: skip
        _summary(s, cid, OCT, 200000, 200000, 0, 0)
        _summary(s, cid, NOV, 200000, 100000, 100000, 1)
        _summary(s, cid, DEC, 200000, 0, 0, 0)
        s.commit()
    settings = Settings(database_url=pg_url, env="test", _env_file=None)  # type: ignore[call-arg]
    owner = Principal(company_id=cid, owner_id=uuid4(), email="harjot@example.test")
    with TestClient(as_owner(create_app(settings, engine=migrated_engine), owner)) as client:
        yield client
    purge_company(migrated_engine, cid)


def test_analytics_for_a_month_returns_that_months_figures(money: TestClient) -> None:
    nov = money.get("/api/v1/money/analytics", params={"month": "2026-11"}).json()
    assert nov["currentMonth"]["billingMonth"] == "2026-11"
    assert (nov["currentMonth"]["totalScheduled"], nov["currentMonth"]["totalCollected"]) == (2000.0, 1000.0)
    assert nov["previousMonth"]["billingMonth"] == "2026-10"
    dec = money.get("/api/v1/money/analytics", params={"month": "2026-12"}).json()
    assert (dec["currentMonth"]["billingMonth"], dec["currentMonth"]["totalCollected"]) == ("2026-12", 0.0)
    assert dec["previousMonth"]["billingMonth"] == "2026-11"


def test_analytics_without_a_month_names_the_same_month_as_the_ledger(money: TestClient) -> None:
    analytics = money.get("/api/v1/money/analytics").json()
    ledger = money.get("/api/v1/money/rent-ledger").json()
    assert analytics["currentMonth"]["billingMonth"] == ledger["month"]


def test_the_ledger_reports_arrears_over_all_months_beside_the_months_own_overdue(money: TestClient) -> None:
    dec = money.get("/api/v1/money/rent-ledger", params={"month": "2026-12"}).json()
    assert (dec["overdueCount"], dec["totalOverdueEur"]) == (0, 0.0)  # December is not yet due
    assert (dec["arrearsTenantCount"], dec["totalArrearsEur"]) == (1, 1000.0)  # but November still is
    nov = money.get("/api/v1/money/rent-ledger", params={"month": "2026-11"}).json()
    assert (nov["overdueCount"], nov["totalOverdueEur"]) == (1, 1000.0)
    assert (nov["arrearsTenantCount"], nov["totalArrearsEur"]) == (1, 1000.0)


@pytest.mark.parametrize("month", ["2026-13", "2026-00", "nonsense", "2026-1", "26-11"])
def test_an_invalid_month_is_a_422_not_a_guess(money: TestClient, month: str) -> None:
    assert money.get("/api/v1/money/rent-ledger", params={"month": month}).status_code == 422
    assert money.get("/api/v1/money/analytics", params={"month": month}).status_code == 422


def test_a_month_without_data_is_a_404_for_analytics(money: TestClient) -> None:
    assert money.get("/api/v1/money/analytics", params={"month": "2020-01"}).status_code == 404
