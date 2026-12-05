"""Executive briefing (#7): collect the facts, let the agent write them up (template fallback), schedule the runs.

Daily at `companies.briefing_time` and weekly on `weekly_weekday` at `weekly_time`, both in the company timezone.
Each run is a `timers` row keyed by its local date, so a re-run of the scheduler never doubles a briefing.
"""

from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, Engine, func, select
from sqlalchemy.orm import Session

from app.contracts import Category, Direction, Urgency
from app.core.errors import AgentFailedError, NotFoundError
from app.core.localtime import as_utc, local_timeline_bounds
from app.core.logging import get_logger
from app.core.settings import Settings
from app.db.enums import ActionStatus, ApprovalStatus, PipelineStatus
from app.db.models import ActionRow, Approval, Case, Company, MessageRow, Person, Timer
from app.llm.agents.briefing import BRIEFING, BriefingFacts, Kind, briefing_prompt, fallback_briefing, render_text
from app.llm.calls import CallContext, run_agent
from app.pipeline import case_repo, timers, work_repo

log = get_logger(__name__)
DAILY, WEEKLY = "briefing.daily", "briefing.weekly"


def _label(session: Session, case: Case) -> str:
    name = (
        session.scalar(
            select(Person.display_name).where(Person.company_id == case.company_id, Person.id == case.primary_person_id)
        )
        or "Unknown sender"
    )
    return f"{name} · {case.category.value}"


def _first_line(text: str) -> str:
    return text.splitlines()[0][:120] if text else "no summary yet"


def _collect_timeline_and_queues(
    session: Session, company_id: UUID, tz: ZoneInfo, now: datetime
) -> tuple[list[str], list[str], list[str], int]:
    """Split open urgent cases and pending approvals into Today, Past 30d, and Older (>30d) buckets."""
    today_start, tomorrow_start, thirty_days_ago = local_timeline_bounds(now, tz)

    today_inbound_mails = int(
        session.scalar(
            select(func.count(MessageRow.id)).where(
                MessageRow.company_id == company_id,
                MessageRow.direction == Direction.inbound,
                MessageRow.sent_at >= today_start,
                MessageRow.sent_at < tomorrow_start,
            )
        )
        or 0
    )

    open_cases = session.scalars(
        select(Case)
        .where(
            Case.company_id == company_id,
            Case.state.in_(case_repo.OPEN_STATES),
            Case.category != Category.spam,
        )
        .order_by(Case.opened_at.desc(), Case.id.desc())
    ).all()

    today_open = 0
    today_urgent = 0
    past_30d_urgent = 0
    older_open = 0
    older_urgent = 0
    urgent_lines: list[str] = []

    for c in open_cases:
        opened = as_utc(c.opened_at) if c.opened_at else today_start
        is_urgent = c.urgency in (Urgency.emergency, Urgency.high)
        if opened >= today_start:
            today_open += 1
            if is_urgent:
                today_urgent += 1
                urgent_lines.append(f"[today][{c.urgency.value}] {_label(session, c)}: {_first_line(c.summary)}")
        elif opened >= thirty_days_ago:
            if is_urgent:
                past_30d_urgent += 1
                urgent_lines.append(f"[{c.urgency.value}] {_label(session, c)}: {_first_line(c.summary)}")
        else:
            older_open += 1
            if is_urgent:
                older_urgent += 1

    approval_rows = session.execute(
        select(ActionRow, Case, Approval.created_at)
        .join(Approval, Approval.action_id == ActionRow.id)
        .join(Case, Case.id == ActionRow.case_id)
        .where(Approval.company_id == company_id, Approval.status == ApprovalStatus.pending)
        .order_by(Approval.created_at.desc())
    ).all()

    today_approvals = 0
    past_30d_approvals = 0
    older_approvals = 0
    approval_lines: list[str] = []
    for a, c, created_at in approval_rows:
        created = as_utc(created_at) if created_at else today_start
        if created >= today_start:
            today_approvals += 1
            approval_lines.append(f"[today] {a.type.value.replace('_', ' ')}: {_label(session, c)}")
        elif created >= thirty_days_ago:
            past_30d_approvals += 1
            approval_lines.append(f"{a.type.value.replace('_', ' ')}: {_label(session, c)}")
        else:
            older_approvals += 1

    open_tasks = work_repo.open_tasks(session, company_id, now=now)
    tasks_due_today = sum(
        1 for t in open_tasks if t.due_at is not None and today_start <= as_utc(t.due_at) < tomorrow_start
    )

    timeline = [
        f"Today: {today_inbound_mails} inbound mail(s), {today_open} new case(s) "
        f"({today_urgent} urgent), {today_approvals} approval(s), {tasks_due_today} task(s) due",
        f"Past 30 days (1-30d ago): {past_30d_urgent} urgent open case(s), {past_30d_approvals} approval(s) waiting",
        f"Older backlog (>30d ago): {older_open} open case(s) ({older_urgent} urgent), "
        f"{older_approvals} approval(s) waiting",
    ]
    return timeline, urgent_lines, approval_lines, len(open_tasks)


def _stats(session: Session, company_id: UUID, since: datetime) -> dict[str, int]:
    def count(where: ColumnElement[bool]) -> int:
        return int(
            session.scalar(select(func.count()).select_from(Case).where(Case.company_id == company_id, where)) or 0
        )

    decided = session.scalar(
        select(func.count())
        .select_from(Approval)
        .where(Approval.company_id == company_id, Approval.decided_at >= since)
    )
    return {
        "cases opened": count(Case.opened_at >= since),
        "cases resolved": count(Case.resolved_at >= since),
        "decisions taken": int(decided or 0),
    }


def collect(engine: Engine, company_id: UUID, kind: Kind, now: datetime) -> BriefingFacts:
    with Session(engine) as session:
        company = session.get(Company, company_id)
        if company is None:
            raise NotFoundError(f"company {company_id} not found")
        tz = ZoneInfo(company.timezone)
        timeline, urgent_lines, approval_lines, _ = _collect_timeline_and_queues(session, company_id, tz, now)
        tasks = [t for t in work_repo.open_tasks(session, company_id, now=now) if t.due_at and t.due_at < now]
        waits = work_repo.overdue_waits(session, company_id, now)
        exceptions = session.scalars(
            select(ActionRow.rationale).where(
                ActionRow.company_id == company_id,
                ActionRow.status == ActionStatus.exception,
                ActionRow.created_at >= now - timedelta(days=7 if kind == "weekly" else 1),
            )
        ).all()
        exceptions = [str(e) for e in exceptions] + _stuck(session, company_id, now)
        return BriefingFacts(
            kind=kind,
            day_label=f"{now.astimezone(tz):%a %d %b}",
            urgent=urgent_lines,
            approvals=approval_lines,
            overdue_tasks=[f"{t.title} (due {t.due_at.astimezone(tz):%a %H:%M})" for t in tasks if t.due_at],
            overdue_waits=[f"{w.about} ({w.chase_count} reminders)" for w in waits],
            exceptions=exceptions,
            stats=_stats(session, company_id, now - timedelta(days=7)) if kind == "weekly" else {},
            timeline_overview=timeline,
        )


def _stuck(session: Session, company_id: UUID, now: datetime) -> list[str]:
    """What fell through: messages that could not be processed, approved actions that were not delivered."""
    failed = session.scalar(
        select(func.count())
        .select_from(MessageRow)
        .where(
            MessageRow.company_id == company_id,
            MessageRow.pipeline_status == PipelineStatus.failed,
            MessageRow.created_at >= now - timedelta(days=7),
        )
    )
    undelivered = session.scalar(
        select(func.count())
        .select_from(ActionRow)
        .where(
            ActionRow.company_id == company_id,
            ActionRow.status.in_([ActionStatus.failed, ActionStatus.approved]),
            ActionRow.created_at >= now - timedelta(days=7),
        )
    )
    lines = [f"{failed} message(s) could not be processed; check them yourself"] if failed else []
    return lines + (
        [f"{undelivered} approved action(s) not delivered (send `resume` if paused)"] if undelivered else []
    )


def compose(engine: Engine, settings: Settings, company_id: UUID, kind: Kind, now: datetime) -> str:
    facts = collect(engine, company_id, kind, now)
    try:
        written = run_agent(
            engine, settings, BRIEFING, briefing_prompt(facts), CallContext(company_id, f"briefing_{kind}")
        ).output
    except AgentFailedError:
        log.warning("briefing.fallback", company_id=str(company_id), kind=kind)
        written = fallback_briefing(facts)
    return render_text(facts, written)


def _next_local(now: datetime, tz: str, at: time, weekday: int | None) -> datetime:
    local = now.astimezone(ZoneInfo(tz))
    day: date = local.date()
    for _ in range(8):
        candidate = datetime.combine(day, at, tzinfo=ZoneInfo(tz))
        if candidate > local and (weekday is None or day.weekday() == weekday):
            return candidate
        day += timedelta(days=1)
    raise AssertionError("unreachable: a matching day exists within a week")


def _ensure(session: Session, company: Company, kind: str, due: datetime) -> bool:
    key = f"{kind}:{due.date().isoformat()}"
    if session.scalar(select(Timer.id).where(Timer.company_id == company.id, Timer.dedupe_key == key)):
        return False
    timers.schedule(session, company.id, kind, due, {"kind": kind.split(".")[1]}, dedupe_key=key)
    return True


def ensure_timers(session: Session, now: datetime) -> int:
    """Every company has its next daily and weekly briefing scheduled (hourly cron; idempotent)."""
    created = 0
    for company in session.scalars(select(Company)).all():
        daily = _next_local(now, company.timezone, company.briefing_time, None)
        weekly = _next_local(now, company.timezone, company.weekly_time, company.weekly_weekday)
        created += _ensure(session, company, DAILY, daily) + _ensure(session, company, WEEKLY, weekly)
    return created
