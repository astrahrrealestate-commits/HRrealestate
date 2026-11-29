"""Dashboard REST API Routes.

Provides executive pulse indicators, unresponsive radar stalled items, prospective
tenant inquiries, and autonomous background execution logs for the EstateOS Today Dashboard.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import Engine, case, func, or_, select
from sqlalchemy.orm import Session

from app.api.dashboard.attention import AttentionItem, AttentionResponse, Viewer, attention_items, ticket_items
from app.api.deps import get_engine
from app.api.inbox.summary import safe_name
from app.api.v1.access import require_section
from app.api.v1.auth import Principal, require_session
from app.contracts import CaseState
from app.core.ids import case_ref
from app.core.rent_data import RENT_DATA_AVAILABLE
from app.db.enums import SendStatus
from app.db.models import ActionRow, Approval, Case, Lease, Person, Send, TenantRentPayment, Unit, WaitRow
from app.directory.brixx.sync import BRIXX_TZ

router = APIRouter(
    prefix="/api/dashboard",
    tags=["dashboard"],
    dependencies=[Depends(require_section("dashboard", also_read=("reports",)))],
)


# ---------------------------------------------------------------------------
# Pydantic Response Models
# ---------------------------------------------------------------------------


class PulseMetricsResponse(BaseModel):
    """Executive pulse metrics for the 3 dashboard pillars and portfolio summary."""

    needsYouCount: int = Field(description="Total action items pending owner decision")
    emergencyCount: int = Field(description="Active emergency incidents requiring immediate dispatch")
    openRentTotalEur: float = Field(description="Total open rent balance for the current billing cycle")
    overdueRentEur: float = Field(description="Total overdue rent balance past grace period")
    overdueTenantsCount: int = Field(description="Count of tenants currently in arrears")
    rentDataAvailable: bool = Field(
        default=False,
        description="False until rent data is mirrored from BRIXX: the rent figures are then 0, not known",
    )
    occupancyPercentage: float = Field(description="Portfolio occupancy percentage (0-100)")
    totalUnits: int = Field(description="Total property units in portfolio")
    occupiedUnits: int = Field(description="Currently leased/occupied units")
    autonomousActionsWeek: int = Field(description="Autonomous actions completed by EstateOS this week")
    hoursSavedWeek: float = Field(description="Estimated management hours saved this week")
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
        occupied = session.scalar(  # a current lease: started, and open-ended or not yet ended (as the units list)
            select(func.count(func.distinct(Lease.unit_id))).where(
                Lease.company_id == cid,
                Lease.valid_from <= now.date(),
                or_(Lease.valid_to.is_(None), Lease.valid_to >= now.date()),
            )
        )
        sent_week = session.scalar(
            select(func.count(Send.id)).where(
                Send.company_id == cid, Send.status == SendStatus.sent, Send.attempted_at >= now - timedelta(days=7)
            )
        )

        # Query live tenant rent ledger metrics for current/latest billing cycle
        open_rent_eur = 0.0
        overdue_rent_eur = 0.0
        overdue_tenants_cnt = 0
        rent_available = RENT_DATA_AVAILABLE

        latest_billing_month = session.scalar(
            select(func.max(TenantRentPayment.billing_month)).where(TenantRentPayment.company_id == cid)
        )
        if latest_billing_month is not None:
            rent_stats = session.execute(
                select(
                    func.sum(TenantRentPayment.contract_rent_cents),
                    func.sum(
                        case(
                            (
                                TenantRentPayment.status == "overdue",
                                TenantRentPayment.contract_rent_cents - TenantRentPayment.amount_paid_cents,
                            ),
                            else_=0,
                        )
                    ),
                    func.count(
                        case(
                            (TenantRentPayment.status == "overdue", 1),
                        )
                    ),
                ).where(
                    TenantRentPayment.company_id == cid,
                    TenantRentPayment.billing_month == latest_billing_month,
                )
            ).first()
            if rent_stats and rent_stats[0] is not None:
                scheduled_cents = rent_stats[0] or 0
                overdue_cents = rent_stats[1] or 0
                overdue_tenants_cnt = int(rent_stats[2] or 0)
                open_rent_eur = round(float(scheduled_cents) / 100.0, 2)
                overdue_rent_eur = round(float(overdue_cents) / 100.0, 2)
                rent_available = True

    total, leased = total_units or 0, occupied or 0
    return PulseMetricsResponse(
        needsYouCount=pending or 0,
        emergencyCount=emergencies or 0,
        openRentTotalEur=open_rent_eur,
        overdueRentEur=overdue_rent_eur,
        overdueTenantsCount=overdue_tenants_cnt,
        rentDataAvailable=rent_available,
        occupancyPercentage=round(leased / total * 100, 1) if total else 0.0,
        totalUnits=total,
        occupiedUnits=leased,
        autonomousActionsWeek=sent_week or 0,
        hoursSavedWeek=0.0,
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


@router.get(
    "/briefing",
    dependencies=[Depends(require_section("dashboard"))],
    response_model=BriefingResponse,
    summary="Get Executive Morning Pulse / Weekly Briefing",
    description="A short briefing built only from the company's own counts: urgent cases, pending approvals, cases.",
)
def get_executive_briefing(
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
    kind: str = Query(default="daily", description="daily or weekly"),
) -> BriefingResponse:
    cid = principal.company_id
    now = datetime.now(UTC)
    with Session(engine) as session:
        # 1. Immediate Action: Pending approvals (drafts waiting for review)
        approvals_query = (
            select(ActionRow, Case, Person.display_name)
            .join(Approval, Approval.action_id == ActionRow.id)
            .join(Case, Case.id == ActionRow.case_id)
            .outerjoin(Person, Person.id == Case.primary_person_id)
            .where(Approval.company_id == cid, Approval.status == "pending")
            .order_by(Approval.created_at.desc())
        )
        pending_rows = session.execute(approvals_query).all()
        pending_n = len(pending_rows)

        # 2. Urgent / Emergencies across all categories
        urgent_query = (
            select(Case, Person.display_name)
            .outerjoin(Person, Person.id == Case.primary_person_id)
            .where(Case.company_id == cid, Case.urgency.in_(["emergency", "high"]), Case.state.in_(OPEN_CASE_STATES))
            .order_by((Case.urgency == "emergency").desc(), Case.opened_at.desc())
        )
        urgent_rows = session.execute(urgent_query).all()

        # 3. Carried over / Stale items: waits overdue and stale pending approvals (>24h)
        stale_cutoff = now - timedelta(hours=24)
        stale_approvals = [
            (act, c, name) for act, c, name in pending_rows if act.created_at and act.created_at < stale_cutoff
        ]

        overdue_waits = session.execute(
            select(WaitRow, Case, Person.display_name)
            .join(Case, Case.id == WaitRow.case_id)
            .outerjoin(Person, Person.id == WaitRow.party_person_id)
            .where(
                WaitRow.company_id == cid,
                WaitRow.status == "waiting",
                WaitRow.expected_by < now,
            )
            .order_by(WaitRow.expected_by.asc())
            .limit(5)
        ).all()

        # 4. Operations pulse by active category
        category_counts = session.execute(
            select(Case.category, func.count(Case.id))
            .where(Case.company_id == cid, Case.state.in_(OPEN_CASE_STATES))
            .group_by(Case.category)
        ).all()
        open_cases_total = sum(c for _, c in category_counts)

        # 5. Weekly stats (resolved cases & decisions over past 7 days)
        week_ago = now - timedelta(days=7)
        resolved_7d = (
            session.scalar(
                select(func.count(Case.id)).where(
                    Case.company_id == cid, Case.state == CaseState.resolved, Case.resolved_at >= week_ago
                )
            )
            or 0
        )
        decisions_7d = (
            session.scalar(
                select(func.count(Approval.id)).where(Approval.company_id == cid, Approval.decided_at >= week_ago)
            )
            or 0
        )

        brixx = attention_items(session, cid, _today(), _viewer(principal))

    sections: list[BriefingSection] = []

    # Section A: Needs Your Decision (Pending Approvals)
    for act, c, name in pending_rows[:3]:
        act_type_clean = act.type.value.replace("_", " ").capitalize() if hasattr(act.type, "value") else str(act.type)
        cat_name = c.category.value.capitalize() if hasattr(c.category, "value") else str(c.category)
        sections.append(
            BriefingSection(
                category="Needs Your Call",
                headline=f"{act_type_clean} · {name or 'Contact'} ({cat_name})",
                details=(c.summary or act.rationale or "Draft reply awaiting sign-off")[:180],
                urgency="high",
                threadId=str(c.id),
                actionLabel="Review draft",
            )
        )

    # Section B: Emergencies & Urgent Matters
    for c, name in urgent_rows[:3]:
        # Skip if already listed in approvals
        if any(sec.threadId == str(c.id) for sec in sections):
            continue
        cat_name = c.category.value.capitalize() if hasattr(c.category, "value") else str(c.category)
        urg_label = "Emergency" if c.urgency == "emergency" else "High priority"
        sections.append(
            BriefingSection(
                category="Urgent Triage",
                headline=f"[{urg_label}] {name or 'Matter'} · {cat_name}",
                details=(c.summary or "Urgent case needs attention")[:180],
                urgency="emergency" if c.urgency == "emergency" else "high",
                threadId=str(c.id),
                actionLabel="Open case",
            )
        )

    # Section C: Carried Over / Unfinished Work
    for _act, c, name in stale_approvals[:2]:
        if any(sec.threadId == str(c.id) for sec in sections):
            continue
        cat_name = c.category.value.capitalize() if hasattr(c.category, "value") else str(c.category)
        sections.append(
            BriefingSection(
                category="Carried Over",
                headline=f"Pending >24h · {name or 'Draft'} ({cat_name})",
                details=(c.summary or "Draft has been waiting for your review since yesterday")[:180],
                urgency="normal",
                threadId=str(c.id),
                actionLabel="Review draft",
            )
        )

    for w, c, name in overdue_waits[:2]:
        cat_name = c.category.value.capitalize() if hasattr(c.category, "value") else str(c.category)
        sections.append(
            BriefingSection(
                category="Carried Over",
                headline=f"Awaiting reply · {name or 'Third party'} ({cat_name})",
                details=f"{w.about} ({w.chase_count} reminder{'s' if w.chase_count != 1 else ''} sent)",
                urgency="normal",
                threadId=str(c.id),
                actionLabel="View thread",
            )
        )

    # Section D: Category Summary Pulse
    cat_items = [
        f"{cat.value.replace('_', ' ').capitalize()} ({count})"
        for cat, count in category_counts
        if cat != "spam" and count > 0
    ]
    if cat_items:
        sections.append(
            BriefingSection(
                category="Category Pulse",
                headline="Active open desks",
                details="  ·  ".join(cat_items),
                urgency="normal",
            )
        )

    # Include any BRIXX items
    sections.extend(_brixx_sections(brixx))

    weekly = kind == "weekly"
    brixx_urgent = [item for item in brixx if item.urgent]
    top_urgent_n = len(urgent_rows)
    total_urgent_n = top_urgent_n + len(brixx_urgent)
    if weekly:
        headline_text = (
            f"Weekly review: {_plural(open_cases_total, 'open case')}, {_plural(total_urgent_n, 'urgent matter')}."
        )
        resolved_phrase = f"{resolved_7d} cases resolved and {decisions_7d} decisions executed"
        stale_phrase = (
            f"{len(stale_approvals)} draft approvals pending review" if stale_approvals else "no stale drafts"
        )
        waits_phrase = f"{len(overdue_waits)} overdue third-party responses" if overdue_waits else "no overdue waits"
        emergency_phrase = (
            f"{total_urgent_n} high-urgency matter(s) remain open" if total_urgent_n else "all urgent issues cleared"
        )

        executive_summary = (
            f"Weekly operational health is steady: across your portfolio, {resolved_phrase} over the past 7 days. "
            f"Heading into the coming week, {emergency_phrase}, with {stale_phrase} and {waits_phrase}."
        )
    else:
        headline_text = (
            f"Morning pulse: {_plural(total_urgent_n, 'matter')} need attention; "
            f"{_plural(pending_n, 'draft')} awaiting your review."
        )
        if pending_n > 0:
            top_decisions = [
                f"{act.type.value.replace('_', ' ')} for {name or 'contact'}" for act, _, name in pending_rows[:2]
            ]
            action_phrase = f"You have {pending_n} decision(s) waiting for review ({', '.join(top_decisions)})."
        else:
            action_phrase = "All draft approvals are cleared."

        if total_urgent_n > 0:
            top_u = urgent_rows[0] if urgent_rows else None
            if top_u and top_u[0].summary:
                summary_snippet = top_u[0].summary[:60]
            elif brixx_urgent:
                summary_snippet = brixx_urgent[0].title
            else:
                summary_snippet = "needs triage"
            top_name = top_u[1] if top_u and top_u[1] else "case"
            urgent_phrase = f"{total_urgent_n} priority issue(s) active, notably {top_name}: {summary_snippet}."
        else:
            urgent_phrase = "No emergency or high-urgency incidents reported."

        carried_phrase = (
            f" {len(stale_approvals)} unapproved draft(s) carried over from yesterday." if stale_approvals else ""
        )

        executive_summary = (
            f"Daily operational overview: {action_phrase} {urgent_phrase}{carried_phrase} "
            f"Clearing pending decisions will keep tenant and contractor workflows moving smoothly."
        )

    if pending_n > 0:
        summary_sentence = f"{_plural(pending_n, 'decision')} waiting on you."
    elif top_urgent_n == 0:
        summary_sentence = "All priority decisions clear for today."
    else:
        summary_sentence = f"{top_urgent_n} urgent matter active."

    return BriefingResponse(
        headline=headline_text,
        summarySentence=summary_sentence,
        executiveSummary=executive_summary,
        sections=sections,
        generatedAt=now.isoformat(),
    )
