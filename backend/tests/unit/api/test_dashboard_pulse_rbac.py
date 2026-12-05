from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.api.dashboard.routes import QuoteMarketSummary, get_pulse_metrics
from app.api.v1.auth import Principal
from app.api.v1.sections import Access
from app.context.rent_view import ArrearsTotals


def _fake_session(scalar_values: list[object]) -> MagicMock:
    session = MagicMock()
    session.scalar.side_effect = scalar_values
    return session


def test_pulse_hides_rent_and_tenant_fields_for_restricted_dashboard_profile() -> None:
    principal = Principal(
        company_id=uuid4(),
        owner_id=uuid4(),
        email="dash@example.test",
        access=Access(role="member", sections=frozenset({"dashboard"})),
    )
    session = _fake_session([2, 1, 10, 8, 5])
    with (
        patch("app.api.dashboard.routes.Session", return_value=nullcontext(session)),
        patch("app.api.dashboard.routes.ticket_items", return_value=[]),
        patch("app.api.dashboard.routes.arrears_totals") as arrears_mock,
        patch("app.api.dashboard.routes._tenant_and_lease_counts") as tenants_mock,
        patch("app.api.dashboard.routes._upcoming_billings_summary") as upcoming_mock,
        patch("app.api.dashboard.routes._quote_market_summary") as quote_mock,
    ):
        res = get_pulse_metrics(engine=MagicMock(), principal=principal)

    arrears_mock.assert_not_called()
    tenants_mock.assert_not_called()
    upcoming_mock.assert_not_called()
    quote_mock.assert_not_called()
    assert res.openRentTotalEur is None
    assert res.overdueRentEur is None
    assert res.overdueTenantsCount is None
    assert res.totalTenantsCount is None
    assert res.expiringLeases90dCount is None
    assert res.upcomingBillingsEur is None
    assert res.upcomingBillingsCount is None
    assert res.nextBillingDueDate is None
    assert res.quoteMarketSummary is None
    assert res.rentDataAvailable is False
    assert res.needsYouCount == 2
    assert res.totalUnits == 10
    assert res.occupiedUnits == 8


def test_pulse_returns_full_kpis_for_authorized_profile() -> None:
    principal = Principal(
        company_id=uuid4(),
        owner_id=uuid4(),
        email="owner@example.test",
        access=Access(role="member", sections=frozenset({"dashboard", "money", "tenants"})),
    )
    session = _fake_session([1, 0, 10, 9, 3, True])
    with (
        patch("app.api.dashboard.routes.Session", return_value=nullcontext(session)),
        patch("app.api.dashboard.routes.ticket_items", return_value=[SimpleNamespace(urgent=True)]),
        patch(
            "app.api.dashboard.routes.arrears_totals",
            return_value=ArrearsTotals(open_cents=50000, owed_cents=25000, tenants=2, invoices=0),
        ),
        patch("app.api.dashboard.routes._tenant_and_lease_counts", return_value=(42, 3)),
        patch("app.api.dashboard.routes._upcoming_billings_summary", return_value=(18450.0, 11, "2026-12-01")),
        patch(
            "app.api.dashboard.routes._quote_market_summary",
            return_value=QuoteMarketSummary(reviewedCount=4, aboveMarketCount=1, potentialSavingsEur=620.0),
        ),
    ):
        res = get_pulse_metrics(engine=MagicMock(), principal=principal)

    assert res.openRentTotalEur == 500.0
    assert res.overdueRentEur == 250.0
    assert res.overdueTenantsCount == 2
    assert res.rentDataAvailable is True
    assert res.emergencyCount == 1
    assert res.totalTenantsCount == 42
    assert res.expiringLeases90dCount == 3
    assert res.upcomingBillingsEur == 18450.0
    assert res.upcomingBillingsCount == 11
    assert res.nextBillingDueDate == "2026-12-01"
    assert res.quoteMarketSummary == QuoteMarketSummary(reviewedCount=4, aboveMarketCount=1, potentialSavingsEur=620.0)
