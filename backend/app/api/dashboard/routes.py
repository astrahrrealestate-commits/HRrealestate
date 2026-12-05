"""Dashboard REST API Routes.

Provides executive pulse indicators, unresponsive radar stalled items, prospective
tenant inquiries, and autonomous background execution logs for the EstateOS Today Dashboard.
"""

from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import Engine, exists, func, or_, select
from sqlalchemy.orm import Session

from app.api.dashboard.attention import AttentionItem, AttentionResponse, Viewer, attention_items, ticket_items
from app.api.dashboard.briefing_text import DailyFacts, WeeklyFacts, daily_text, weekly_text
from app.api.dashboard.waiting import waiting_decisions
from app.api.deps import get_engine
from app.api.inbox.summary import safe_name
from app.api.v1.access import require_section
from app.api.v1.auth import Principal, require_session
from app.context.rent_view import arrears_totals
from app.contracts import CaseState
from app.contracts.finance import Verdict
from app.core.ids import case_ref
from app.core.rent_data import RENT_DATA_AVAILABLE
from app.db.enums import PersonKind, SendStatus
from app.db.models import ActionRow, Approval, Case, Lease, Person, Send, TenantRentPayment, Unit, WaitRow
from app.directory.brixx.sync import BRIXX_TZ
from app.finance import repo_read

router = APIRouter(
    prefix="/api/dashboard",
    tags=["dashboard"],
    dependencies=[Depends(require_section("dashboard", also_read=("reports",)))],
)


# ---------------------------------------------------------------------------
# Pydantic Response Models
# ---------------------------------------------------------------------------


class QuoteMarketSummary(BaseModel):
    """Summary of contractor quotes benchmarked against market prices."""

    reviewedCount: int = 0
    aboveMarketCount: int = 0
    potentialSavingsEur: float = 0.0


class PulseMetricsResponse(BaseModel):
    """Executive pulse metrics for dashboard KPIs and portfolio summary."""

    needsYouCount: int = Field(description="Total action items pending owner decision")
    emergencyCount: int = Field(description="Active emergency incidents requiring immediate dispatch")
    openRentTotalEur: float | None = Field(
        default=None,
        description="Rent invoiced up to this month and not yet paid (null when profile lacks money access)",
    )
    overdueRentEur: float | None = Field(
        default=None,
        description="Everything still owed on overdue invoices, all months (null when profile lacks money access)",
    )
    overdueTenantsCount: int | None = Field(
        default=None,
        description="Tenants with at least one overdue invoice, any month (null when profile lacks money access)",
    )
    rentDataAvailable: bool = Field(
        default=False,
        description="False until rent data is mirrored from BRIXX: the rent figures are then 0, not known",
    )
    occupancyPercentage: float = Field(description="Portfolio occupancy percentage (0-100)")
    totalUnits: int = Field(description="Total property units in portfolio")
    occupiedUnits: int = Field(description="Currently leased/occupied units")
    autonomousActionsWeek: int = Field(description="Autonomous actions completed by EstateOS this week")
    hoursSavedWeek: float = Field(description="Estimated management hours saved this week")
    totalTenantsCount: int | None = Field(
        default=None,
        description="Total tenants in directory (null when profile lacks tenants and properties access)",
    )
    expiringLeases90dCount: int | None = Field(
        default=None,
        description="BRIXX leases ending within 90 days (null when profile lacks tenants and properties access)",
    )
    upcomingBillingsEur: float | None = Field(
        default=None,
        description="Pending or partial rent billings due on or after today (null when profile lacks money access)",
    )
    upcomingBillingsCount: int | None = Field(
        default=None,
        description="Count of upcoming pending/partial rent invoices (null when profile lacks money access)",
    )
    nextBillingDueDate: str | None = Field(
        default=None,
        description="Earliest due date (YYYY-MM-DD) among upcoming billings (null when none or unauthorized)",
    )
    quoteMarketSummary: QuoteMarketSummary | None = Field(
        default=None,
        description="Market benchmark verdict rollup for contractor quotes (null when profile lacks money access)",
    )
    syncedAt: str = Field(description="ISO timestamp of data synchronization")


class StalledWaitItem(BaseModel):
    """Single stalled item awaiting reply from a tenant, contractor, or utility."""

    id: str
    caseRef: str
    ticketNumber: str | None = None
    unitLabel: str
    partyName: str
    partyRole: str
    issueSummary: str
    daysWaiting: int
    chasersSent: int
    proposedActionLabel: str


class RadarResponse(BaseModel):
    """List of stalled items for the Unresponsive Radar card."""

    items: list[StalledWaitItem]
    total: int


class ProspectiveInquiryItem(BaseModel):
    """Prospective tenant inquiry or viewing request lead."""

    id: str
    name: str
    contact: str
    channel: str = Field(description="gmail or whatsapp")
    unit: str
    moveIn: str
    request: str
    qualification: str
    status: str


class InquiriesResponse(BaseModel):
    """List of prospective inquiries for the Today dashboard card."""

    inquiries: list[ProspectiveInquiryItem]
    total: int


class AutonomousActionLogItem(BaseModel):
    """Record of an autonomous background action executed by EstateOS."""

    id: str
    timestamp: str
    actionText: str
    entityRef: str
    tag: str


class LogsResponse(BaseModel):
    """List of autonomous operation logs for the dashboard audit trail card."""

    logs: list[AutonomousActionLogItem]
    total: int


# ---------------------------------------------------------------------------
# API Routes
# ---------------------------------------------------------------------------


def _today() -> date:
    """The owner's calendar day (BRIXX dates are Europe/Amsterdam), not UTC's."""
    return datetime.now(UTC).astimezone(BRIXX_TZ).date()


def _viewer(principal: Principal) -> Viewer:
    return Viewer(money=principal.access.can("money"), inbox=principal.access.can("inbox"))


def _party_name(party: Person | None, principal: Principal) -> str:
    if party is None:
        return "Whoever answers"
    return party.display_name if principal.access.can("inbox") else safe_name(party.display_name)


OPEN_CASE_STATES = (CaseState.open, CaseState.waiting_on_owner, CaseState.waiting_on_third_party)
_ABOVE_MARKET_VERDICTS = frozenset({Verdict.above_market, Verdict.well_above_market, Verdict.above_agreed})


def _tenant_and_lease_counts(session: Session, company_id: UUID, today: date) -> tuple[int, int]:
    """Counts directory tenants (matching `/api/tenants`) and BRIXX leases ending within 90 days."""
    tenant_count = session.scalar(
        select(func.count(Person.id)).where(
            Person.company_id == company_id,
            Person.kind == PersonKind.tenant,
            Person.display_name.is_not(None),
            Person.display_name != "",
            Person.display_name.not_like("%@%"),
        )
    )
    expiring_leases = session.scalar(
        select(func.count(Lease.id)).where(
            Lease.company_id == company_id,
            Lease.brixx_ref.is_not(None),
            Lease.valid_to.is_not(None),
            Lease.valid_to >= today,
            Lease.valid_to <= today + timedelta(days=90),
        )
    )
    return int(tenant_count or 0), int(expiring_leases or 0)


def _upcoming_billings_summary(session: Session, company_id: UUID, today: date) -> tuple[float, int, str | None]:
    """Sums pending/partial rent invoices not yet past due and finds the earliest due date."""
    unpaid_expr = TenantRentPayment.contract_rent_cents - TenantRentPayment.amount_paid_cents
    total_cents, count, next_due = session.execute(
        select(
            func.coalesce(func.sum(unpaid_expr), 0),
            func.count(TenantRentPayment.id),
            func.min(TenantRentPayment.due_date),
        ).where(
            TenantRentPayment.company_id == company_id,
            TenantRentPayment.status.in_(("pending", "partial")),
            TenantRentPayment.due_date >= today,
        )
    ).one()
    return round(int(total_cents or 0) / 100.0, 2), int(count or 0), next_due.isoformat() if next_due else None


def _quote_market_summary(session: Session, company_id: UUID) -> QuoteMarketSummary:
    """Aggregates latest contractor quote market-price verdicts for the company."""
    rows = repo_read.list_quotes(session, company_id, limit=50)
    reviewed = [r.latest for r in rows if r.latest is not None]
    above = [rev for rev in reviewed if rev.verdict in _ABOVE_MARKET_VERDICTS]
    savings = sum(float(rev.overcharge) for rev in above if rev.overcharge > 0)
    return QuoteMarketSummary(
        reviewedCount=len(reviewed),
        aboveMarketCount=len(above),
        potentialSavingsEur=round(savings, 2),
    )


@router.get(
    "/pulse",
    dependencies=[Depends(require_section("dashboard"))],
    response_model=PulseMetricsResponse,
    summary="Get Executive Pulse Metrics",
    description=(
        "Counts what needs the owner (pending approvals, emergencies), the company's units and how many have a "
        "current lease. Rent figures are 0 with `rentDataAvailable=false` until rent data is mirrored from BRIXX."
    ),
)
def get_pulse_metrics(
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> PulseMetricsResponse:
    """Returns the executive pulse for the signed-in company. A database error is an error, never made-up numbers."""
    cid = principal.company_id
    now = datetime.now(UTC)
    with Session(engine) as session:
        pending = session.scalar(
            select(func.count(Approval.id)).where(Approval.company_id == cid, Approval.status == "pending")
        )
        emergencies = session.scalar(
            select(func.count(Case.id)).where(
                Case.company_id == cid, Case.urgency == "emergency", Case.state.in_(OPEN_CASE_STATES)
            )
        )
        urgent_brixx = ticket_items(session, cid, _today(), Viewer(money=False, inbox=False))
        emergencies = (emergencies or 0) + sum(t.urgent for t in urgent_brixx)  # BRIXX tickets flagged urgent
        total_units = session.scalar(select(func.count(Unit.id)).where(Unit.company_id == cid, Unit.valid_to.is_(None)))
        today = _today()
        occupied = session.scalar(  # a current lease on an active unit: started, and open-ended or not yet ended
            select(func.count(func.distinct(Lease.unit_id)))
            .join(Unit, Unit.id == Lease.unit_id)
            .where(
                Lease.company_id == cid,
                Unit.company_id == cid,
                Unit.valid_to.is_(None),
                Lease.valid_from <= today,
                or_(Lease.valid_to.is_(None), Lease.valid_to >= today),
            )
        )
        sent_week = session.scalar(
            select(func.count(Send.id)).where(
                Send.company_id == cid, Send.status == SendStatus.sent, Send.attempted_at >= now - timedelta(days=7)
            )
        )

        # One definition of overdue and open rent for every screen (app.context.rent_view): all months, not the latest.
        # Profiles without money/tenants/properties access never receive gated figures (ADR 0012).
        if principal.access.can("tenants") or principal.access.can("properties"):
            total_tenants, expiring_leases = _tenant_and_lease_counts(session, cid, today)
        else:
            total_tenants, expiring_leases = None, None

        if principal.access.can("money"):
            arrears = arrears_totals(session, cid, today)
            has_ledger = session.scalar(select(exists().where(TenantRentPayment.company_id == cid)))
            rent_available = RENT_DATA_AVAILABLE or bool(has_ledger)
            open_rent: float | None = round(arrears.open_cents / 100.0, 2)
            overdue_rent: float | None = round(arrears.owed_cents / 100.0, 2)
            overdue_tenants: int | None = arrears.tenants
            upcoming_eur, upcoming_count, next_due = _upcoming_billings_summary(session, cid, today)
            quote_market: QuoteMarketSummary | None = _quote_market_summary(session, cid)
        else:
            rent_available = False
            open_rent = None
            overdue_rent = None
            overdue_tenants = None
            upcoming_eur, upcoming_count, next_due = None, None, None
            quote_market = None

    total, leased = total_units or 0, occupied or 0
    return PulseMetricsResponse(
        needsYouCount=pending or 0,
        emergencyCount=emergencies or 0,
        openRentTotalEur=open_rent,
        overdueRentEur=overdue_rent,
        overdueTenantsCount=overdue_tenants,
        rentDataAvailable=rent_available,
        occupancyPercentage=round(leased / total * 100, 1) if total else 0.0,
        totalUnits=total,
        occupiedUnits=leased,
        autonomousActionsWeek=sent_week or 0,
        hoursSavedWeek=0.0,
        totalTenantsCount=total_tenants,
        expiringLeases90dCount=expiring_leases,
        upcomingBillingsEur=upcoming_eur,
        upcomingBillingsCount=upcoming_count,
        nextBillingDueDate=next_due,
        quoteMarketSummary=quote_market,
        syncedAt=now.isoformat(),
    )


@router.get(
    "/attention",
    dependencies=[Depends(require_section("dashboard"))],
    response_model=AttentionResponse,
    summary="Get BRIXX Attention Items",
    description=(
        "What BRIXX says needs the owner: open tickets, overdue rent per tenant, leases ending within 90 days. "
        "Urgent = ticket flagged urgent in BRIXX, rent more than 60 days late, lease ending within 30 days."
    ),
)
def get_attention(
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
    limit: int = Query(default=12, ge=1, le=50, description="Max items to return"),
) -> AttentionResponse:
    with Session(engine) as session:
        items = attention_items(session, principal.company_id, _today(), _viewer(principal))
    return AttentionResponse(
        items=items[:limit],
        total=len(items),
        urgentCount=sum(i.urgent for i in items),
        urgentExcludingRent=sum(i.urgent and i.kind != "rent" for i in items),
    )


@router.get(
    "/radar",
    dependencies=[Depends(require_section("dashboard"))],
    response_model=RadarResponse,
    summary="Get Unresponsive Cases Radar",
    description=(
        "Lists open waits (someone owes an answer) that are past their expected time, with who, where and how long."
    ),
)
def get_unresponsive_radar(
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
    limit: int = Query(default=10, ge=1, le=50, description="Max items to return"),
) -> RadarResponse:
    cid = principal.company_id
    now = datetime.now(UTC)
    items: list[StalledWaitItem] = []
    with Session(engine) as session:
        rows = list(
            session.scalars(
                select(WaitRow)
                .where(WaitRow.company_id == cid, WaitRow.status == "waiting", WaitRow.expected_by <= now)
                .order_by(WaitRow.expected_by.asc())
                .limit(limit)
            ).all()
        )
        case_ids = {r.case_id for r in rows}
        party_ids = {r.party_person_id for r in rows if r.party_person_id}
        cases_by_id = (
            {c.id: c for c in session.scalars(select(Case).where(Case.company_id == cid, Case.id.in_(case_ids))).all()}
            if case_ids
            else {}
        )
        unit_ids = {c.unit_id for c in cases_by_id.values() if c.unit_id}
        units_by_id = (
            {u.id: u for u in session.scalars(select(Unit).where(Unit.company_id == cid, Unit.id.in_(unit_ids))).all()}
            if unit_ids
            else {}
        )
        parties_by_id = (
            {
                p.id: p
                for p in session.scalars(select(Person).where(Person.company_id == cid, Person.id.in_(party_ids))).all()
            }
            if party_ids
            else {}
        )
        for r in rows:
            case = cases_by_id.get(r.case_id)
            unit = units_by_id.get(case.unit_id) if case is not None and case.unit_id else None
            party = parties_by_id.get(r.party_person_id) if r.party_person_id else None
            items.append(
                StalledWaitItem(
                    id=str(r.id),
                    caseRef=f"#cs-{case_ref(r.case_id)}",
                    unitLabel=(unit.address or unit.label) if unit else "",
                    partyName=_party_name(party, principal),
                    partyRole=party.kind.value if party else "",
                    issueSummary=r.about or "Awaiting a response",
                    daysWaiting=max(0, (now - r.expected_by).days),
                    chasersSent=r.chase_count,
                    proposedActionLabel="Send follow-up nudge",
                )
            )
    return RadarResponse(items=items, total=len(items))


@router.get(
    "/inquiries",
    dependencies=[Depends(require_section("dashboard"))],
    response_model=InquiriesResponse,
    summary="Get Prospective Tenant Inquiries",
    description="Prospective tenant leads. Empty until inquiries are captured; EstateOS does not invent leads.",
)
def get_prospective_inquiries() -> InquiriesResponse:
    return InquiriesResponse(inquiries=[], total=0)


@router.get(
    "/logs",
    response_model=LogsResponse,
    summary="Get Autonomous Background Logs",
    description="Recent actions completed by EstateOS: replies sent after the owner approved them.",
)
def get_autonomous_logs(
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
    limit: int = Query(default=5, ge=1, le=20, description="Number of logs to return"),
) -> LogsResponse:
    with Session(engine) as session:
        sends = session.scalars(
            select(Send)
            .where(Send.company_id == principal.company_id, Send.status == SendStatus.sent)
            .order_by(Send.attempted_at.desc())
            .limit(limit)
        ).all()
    logs = [
        AutonomousActionLogItem(
            id=str(snd.id),
            timestamp=snd.attempted_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if snd.attempted_at else "",
            actionText=f"Sent an approved {snd.channel.value} reply",
            entityRef=f"#{case_ref(snd.id)}",
            tag="send",
        )
        for snd in sends
    ]
    return LogsResponse(logs=logs, total=len(logs))


class BriefingSection(BaseModel):
    category: str
    headline: str
    details: str
    urgency: str = "normal"
    threadId: str | None = None
    href: str | None = None  # a page to open when the section is not about one thread
    actionLabel: str | None = None


class BriefingResponse(BaseModel):
    headline: str
    summarySentence: str
    executiveSummary: str = ""
    sections: list[BriefingSection]
    generatedAt: str


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _brixx_sections(items: list[AttentionItem]) -> list[BriefingSection]:
    """One briefing section per kind of BRIXX item that exists; none when BRIXX has nothing for the owner."""
    labels = {
        "ticket": ("Open BRIXX tickets", "open ticket", "open tickets"),
        "rent": ("Rent arrears (BRIXX)", "tenant behind on rent", "tenants behind on rent"),
        "lease": ("Leases ending soon (BRIXX)", "lease ending within 90 days", "leases ending within 90 days"),
    }
    sections = []
    for kind, (category, one, many) in labels.items():
        found = [item for item in items if item.kind == kind]
        if found:
            sections.append(
                BriefingSection(
                    category=category,
                    headline=f"{len(found)} {one if len(found) == 1 else many}",
                    details="; ".join(f"{i.unitLabel or i.title}: {i.detail}" for i in found[:3]),
                    urgency="high" if any(i.urgent for i in found) else "normal",
                )
            )
    return sections


def _category(c: Case) -> str:
    return c.category.value.capitalize() if hasattr(c.category, "value") else str(c.category)


_BRIEFING_DETAIL_LIMIT = 350


def _decision_section(act: ActionRow, c: Case, name: str | None) -> BriefingSection:
    kind = act.type.value.replace("_", " ").capitalize() if hasattr(act.type, "value") else str(act.type)
    return BriefingSection(
        category="Needs Your Call",
        headline=f"{kind} · {name or 'Contact'} ({_category(c)})",
        details=(c.summary or act.rationale or "Draft reply awaiting sign-off")[:_BRIEFING_DETAIL_LIMIT],
        urgency="high",
        threadId=str(c.id),
        actionLabel="Review draft",
    )


def _urgent_section(c: Case, name: str | None, category: str = "Urgent Triage") -> BriefingSection:
    label = "Emergency" if c.urgency == "emergency" else "High priority"
    return BriefingSection(
        category=category,
        headline=f"[{label}] {name or 'Matter'} · {_category(c)}",
        details=(c.summary or "Urgent case needs attention")[:_BRIEFING_DETAIL_LIMIT],
        urgency="emergency" if c.urgency == "emergency" else "high",
        threadId=str(c.id),
        actionLabel="Open case",
    )


def _wait_section(w: WaitRow, c: Case, name: str | None, category: str) -> BriefingSection:
    plural = "s" if w.chase_count != 1 else ""
    return BriefingSection(
        category=category,
        headline=f"Awaiting reply · {name or 'Third party'} ({_category(c)})",
        details=f"{w.about} ({w.chase_count} reminder{plural} sent)",
        threadId=str(c.id),
        actionLabel="View thread",
    )


def _backlog_section(older: int) -> list[BriefingSection]:
    """Everything older that still waits, as one line with a way in: never a list of hundreds."""
    if older <= 0:
        return []
    return [
        BriefingSection(
            category="Backlog",
            headline=_plural(older, "older decision") + " still waiting",
            details="Not new today. Open the inbox's Needs you tab to work through them.",
            href="/inbox?tab=needs_you",
            actionLabel="Open backlog",
        )
    ]


def _daily_sections(
    new_rows: Sequence[Any], new_urgent: Sequence[Any], waits_due: Sequence[Any], older: int, brixx: list[AttentionItem]
) -> list[BriefingSection]:
    """Today: the new decisions, the new urgent matters, the follow-ups due, BRIXX, and the backlog as one line."""
    sections = [_decision_section(act, c, name) for act, c, name in new_rows[:3]]
    listed = {sec.threadId for sec in sections}
    sections += [_urgent_section(c, name) for c, name in new_urgent[:3] if str(c.id) not in listed]
    sections += [_wait_section(w, c, name, "Follow-ups Due") for w, c, name in waits_due[:3]]
    return [*sections, *_brixx_sections(brixx), *_backlog_section(older)]


def _weekly_sections(
    urgent_rows: Sequence[Any],
    overdue_waits: Sequence[Any],
    pending_rows: Sequence[Any],
    category_counts: Sequence[Any],
    brixx: list[AttentionItem],
) -> list[BriefingSection]:
    """The week: what is still urgent, who has not answered, the backlog as one line, and where the work sits."""
    sections = [_urgent_section(c, name, "Still Urgent") for c, name in urgent_rows[:3]]
    sections += [_wait_section(w, c, name, "Overdue Replies") for w, c, name in overdue_waits[:3]]
    sections += _backlog_section(len(pending_rows))
    cat_items = [
        f"{cat.value.replace('_', ' ').capitalize()} ({count})"
        for cat, count in category_counts
        if cat != "spam" and count > 0
    ]
    if cat_items:
        sections.append(
            BriefingSection(category="Category Pulse", headline="Active open desks", details="  ·  ".join(cat_items))
        )
    return [*sections, *_brixx_sections(brixx)]


@router.get(
    "/briefing",
    dependencies=[Depends(require_section("dashboard"))],
    response_model=BriefingResponse,
    summary="Get Executive Morning Pulse / Weekly Briefing",
    description=(
        "The daily briefing is about today: what is new in the last 24 hours and what is due, with the older backlog "
        "as one line. The weekly briefing is about the last 7 days."
    ),
)
def get_executive_briefing(
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
    kind: str = Query(default="daily", description="daily or weekly"),
) -> BriefingResponse:
    cid = principal.company_id
    now = datetime.now(UTC)
    today = _today()
    day_start = datetime.combine(today, time.min, tzinfo=BRIXX_TZ)
    day_end = day_start + timedelta(days=1)
    since = now - timedelta(hours=24)
    week_ago = now - timedelta(days=7)
    with Session(engine) as session:
        pending_rows = waiting_decisions(session, cid, now=now)
        new_rows = [r for r in pending_rows if r[0].created_at and r[0].created_at >= since]
        urgent_rows = session.execute(
            select(Case, Person.display_name)
            .outerjoin(Person, Person.id == Case.primary_person_id)
            .where(Case.company_id == cid, Case.urgency.in_(["emergency", "high"]), Case.state.in_(OPEN_CASE_STATES))
            .order_by((Case.urgency == "emergency").desc(), Case.opened_at.desc())
        ).all()
        new_urgent = [r for r in urgent_rows if r[0].opened_at and r[0].opened_at >= since]
        waits_due = session.execute(
            select(WaitRow, Case, Person.display_name)
            .join(Case, Case.id == WaitRow.case_id)
            .outerjoin(Person, Person.id == WaitRow.party_person_id)
            .where(WaitRow.company_id == cid, WaitRow.status == "waiting", WaitRow.expected_by < day_end)
            .order_by(WaitRow.expected_by.asc())
        ).all()
        overdue_waits = [r for r in waits_due if r[0].expected_by < now]
        category_counts = session.execute(
            select(Case.category, func.count(Case.id))
            .where(Case.company_id == cid, Case.state.in_(OPEN_CASE_STATES))
            .group_by(Case.category)
        ).all()
        opened_7d = session.scalar(
            select(func.count(Case.id)).where(Case.company_id == cid, Case.opened_at >= week_ago)
        )
        resolved_7d = session.scalar(
            select(func.count(Case.id)).where(
                Case.company_id == cid, Case.state == CaseState.resolved, Case.resolved_at >= week_ago
            )
        )
        decisions_7d = session.scalar(
            select(func.count(Approval.id)).where(Approval.company_id == cid, Approval.decided_at >= week_ago)
        )
        brixx = attention_items(session, cid, today, _viewer(principal))

    brixx_urgent = [item for item in brixx if item.urgent]
    weekly = kind == "weekly"
    sections = (
        _weekly_sections(urgent_rows, overdue_waits, pending_rows, category_counts, brixx)
        if weekly
        else _daily_sections(new_rows, new_urgent, waits_due, len(pending_rows) - len(new_rows), brixx)
    )
    if weekly:
        text = weekly_text(
            WeeklyFacts(
                opened=opened_7d or 0,
                resolved=resolved_7d or 0,
                decided=decisions_7d or 0,
                open_urgent=len(urgent_rows) + len(brixx_urgent),
                overdue_waits=len(overdue_waits),
                backlog=len(pending_rows),
            )
        )
    else:
        text = daily_text(
            DailyFacts(
                new_decisions=len(new_rows),
                older_decisions=len(pending_rows) - len(new_rows),
                new_urgent=len(new_urgent),
                older_urgent=len(urgent_rows) - len(new_urgent),
                due_today=len(waits_due),
                brixx_urgent=len(brixx_urgent),
            )
        )
    return BriefingResponse(
        headline=text.headline,
        summarySentence=text.sentence,
        executiveSummary=text.summary,
        sections=sections,
        generatedAt=now.isoformat(),
    )
