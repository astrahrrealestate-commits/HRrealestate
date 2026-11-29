"""The inbox list: tab, filters, search, sort, paging, filter counts and badge counts over every thread.

Within one filter group the chosen options widen the result (or); across groups they narrow it (and). A group's counts
leave its own choice out, so the other options stay visible and countable.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.api.inbox.thread_facts import ThreadFacts, load_thread_facts
from app.db.models import Case, CaseLink, Company, MessageRow, Person
from app.db.models.ingestion import not_chat_only

URGENCY_ALIASES = {"low": ("normal", "low"), "urgent": ("emergency", "high")}
NEEDS_OWNER = ("needs_approval", "rejected")  # a dismissed draft leaves the message unanswered
_URGENCY_RANK = {"emergency": 0, "high": 1, "normal": 2, "low": 3}
GROUPS = ("category", "urgency", "who", "audience", "channel", "period")


@dataclass(frozen=True)
class ThreadQuery:
    tab: str = "all"  # all, needs_you, unread, done, snoozed
    category: Sequence[str] = ()
    urgency: Sequence[str] = ()  # emergency, high, low (normal and low), urgent (emergency and high)
    who: Sequence[str] = ()
    audience: Sequence[str] = ()
    channel: Sequence[str] = ()
    period: Sequence[str] = ()  # this_week, YYYY-MM or YYYY
    search: str = ""
    sort: str = "recent"  # recent, oldest, priority
    limit: int = 20
    offset: int = 0


@dataclass(frozen=True)
class ThreadPage:
    case_ids: list[UUID]
    total: int
    has_more: bool
    facets: dict[str, dict[str, int]] = field(default_factory=dict)
    tab_counts: dict[str, int] = field(default_factory=dict)
    available_periods: list[str] = field(default_factory=list)


def options(raw: str) -> tuple[str, ...]:
    """A comma-separated filter parameter; `all` or empty means no filter."""
    return tuple(p for p in (part.strip() for part in (raw or "").split(",")) if p and p != "all")


def _snoozed(row: ThreadFacts, now: datetime) -> bool:
    return row.snoozed_until is not None and row.snoozed_until > now


def needs_owner(row: ThreadFacts, now: datetime) -> bool:
    return row.status in NEEDS_OWNER and not _snoozed(row, now)


def _in_tab(row: ThreadFacts, tab: str, now: datetime) -> bool:
    if tab == "needs_you":
        return needs_owner(row, now)
    if tab == "unread":
        return not row.is_read
    if tab == "done":
        return row.status == "closed"
    if tab == "snoozed":
        return _snoozed(row, now)
    return True


def _periods_of(row: ThreadFacts, now: datetime, tz: ZoneInfo) -> list[str]:
    local = row.activity_at.astimezone(tz)
    found = [f"{local.year:04d}-{local.month:02d}", f"{local.year:04d}"]
    if row.activity_at >= now - timedelta(days=7):
        found.append("this_week")
    return found


def _values(row: ThreadFacts, group: str, now: datetime, tz: ZoneInfo) -> list[str]:
    if group == "period":
        return _periods_of(row, now, tz)
    if group == "urgency":
        return ["low" if row.urgency == "normal" else row.urgency]
    return [str(getattr(row, group))]


def _matches(row: ThreadFacts, query: ThreadQuery, now: datetime, tz: ZoneInfo, skip: str = "") -> bool:
    for group in GROUPS:
        chosen: Sequence[str] = getattr(query, group)
        if group == skip or not chosen:
            continue
        if group == "urgency":
            if row.urgency not in {u for c in chosen for u in URGENCY_ALIASES.get(c, (c,))}:
                return False
        elif not set(chosen) & set(_values(row, group, now, tz)):
            return False
    return True


def _search_ids(session: Session, company_id: UUID, text: str) -> set[UUID]:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")  # typed text, not a pattern
    pattern = f"%{escaped}%"
    in_messages = exists(
        select(1)
        .select_from(CaseLink)
        .join(MessageRow, MessageRow.id == CaseLink.message_id)
        .where(
            CaseLink.case_id == Case.id,
            CaseLink.company_id == company_id,
            MessageRow.company_id == company_id,
            not_chat_only(),
            or_(
                MessageRow.sender_identity.ilike(pattern),
                MessageRow.text.ilike(pattern),
                MessageRow.meta["subject"].astext.ilike(pattern),
                MessageRow.meta["from_name"].astext.ilike(pattern),
            ),
        )
    )
    in_people = exists(
        select(1).where(
            Person.id == Case.primary_person_id, Person.company_id == company_id, Person.display_name.ilike(pattern)
        )
    )
    return set(
        session.scalars(
            select(Case.id).where(
                Case.company_id == company_id, or_(Case.summary.ilike(pattern), in_messages, in_people)
            )
        )
    )


def _sorted(rows: list[ThreadFacts], sort: str) -> list[ThreadFacts]:
    if sort == "oldest":
        return sorted(rows, key=lambda r: (r.activity_at, r.case_id))
    newest = sorted(rows, key=lambda r: (r.activity_at, r.case_id), reverse=True)
    if sort == "priority":  # open before done, then emergency to low, newest first within each
        return sorted(newest, key=lambda r: (r.status == "closed", _URGENCY_RANK.get(r.urgency, 2)))
    return newest


def _facets(rows: list[ThreadFacts], query: ThreadQuery, now: datetime, tz: ZoneInfo) -> dict[str, dict[str, int]]:
    tabbed = [r for r in rows if _in_tab(r, query.tab, now)]
    return {
        group: dict(
            Counter(v for r in tabbed if _matches(r, query, now, tz, skip=group) for v in _values(r, group, now, tz))
        )
        for group in GROUPS
    }


def list_threads(session: Session, company_id: UUID, query: ThreadQuery, *, now: datetime | None = None) -> ThreadPage:
    now = now or datetime.now(UTC)
    company = session.get(Company, company_id)
    tz = ZoneInfo(company.timezone if company else "Europe/Amsterdam")
    every = load_thread_facts(session, company_id)
    months = sorted({_periods_of(r, now, tz)[0] for r in every}, reverse=True)
    rows = every
    if query.search.strip():
        found = _search_ids(session, company_id, query.search.strip())
        rows = [r for r in every if r.case_id in found]
    filtered = [r for r in rows if _matches(r, query, now, tz)]
    matching = _sorted([r for r in filtered if _in_tab(r, query.tab, now)], query.sort)
    page = matching[query.offset : query.offset + query.limit]
    return ThreadPage(
        case_ids=[r.case_id for r in page],
        total=len(matching),
        has_more=query.offset + len(page) < len(matching),
        facets=_facets(rows, query, now, tz),
        tab_counts={tab: sum(_in_tab(r, tab, now) for r in filtered) for tab in ("needs_you", "unread", "snoozed")},
        available_periods=months,
    )


def stats_counts(session: Session, company_id: UUID, *, now: datetime | None = None) -> dict[str, int]:
    """Badge numbers from the same rows and rules as the list, so a badge always equals what its tab shows."""
    now = now or datetime.now(UTC)
    rows = load_thread_facts(session, company_id)
    needs = [r for r in rows if needs_owner(r, now)]
    open_rows = [r for r in rows if r.status != "closed"]
    return {
        "allCount": len(rows),
        "needsYouCount": len(needs),
        "urgentNeedsYouCount": sum(r.urgency in ("emergency", "high") for r in needs),
        "urgentCount": sum(r.urgency in ("emergency", "high") for r in open_rows),
        "unreadCount": sum(not r.is_read for r in rows),
        "tenantsCount": sum(r.audience == "tenants" for r in rows),
        "contractorsCount": sum(r.audience == "contractors" for r in rows),
        "whatsappCount": sum(r.channel == "whatsapp" for r in rows),
        "gmailCount": sum(r.channel == "gmail" for r in rows),
    }
