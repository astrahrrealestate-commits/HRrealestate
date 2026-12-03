"""The Super Agent's `calendar` searches and moves (ADR 0027): find visits by day, property or person and name the
clashes, or propose a new time for one appointment. Nothing is changed here: a move is the owner's click. An invite's
words are whoever sent it, so every title and place is screened before it is shown."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlencode
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.agent.calendar_time import planned_window
from app.api.agent.cards import ActionButtonData, PreviewCardData
from app.channels.calendar import CalendarUnavailableError, get_calendar_client
from app.contracts import PlanStep
from app.core.localtime import AMSTERDAM, to_local
from app.db.models.calendar import CalendarEventRow
from app.pipeline.concierge_sanitize import shown_name
from app.pipeline.named_records import units_matching, words_of

MAX_SHOWN = 10
MAX_STORED = 500
WINDOW = timedelta(days=90)  # how far Google is searched when no day is named

Resolved = tuple[str | None, PreviewCardData | None, list[ActionButtonData], list[str]]


@dataclass(frozen=True)
class Visit:
    title: str
    start: datetime
    end: datetime
    place: str
    row_id: UUID | None  # None: only on Google Calendar
    proposed: bool = False  # stored by Astra and not yet approved

    def line(self) -> str:
        when = f"{to_local(self.start):%a %d %b · %H:%M}–{to_local(self.end):%H:%M}"
        mark = " (proposed)" if self.proposed else ""
        return f"• **{shown_name(self.title)}**{mark} · {when} · {shown_name(self.place) or 'no location set'}"


def search(session: Session, company_id: UUID, step: PlanStep) -> Resolved:
    day = _day(step.on)
    found = _stored(session, company_id, step, day)
    unread = (
        f"I could not read the day “{shown_name(step.on or '')}”, so I looked at the next months.\n\n"
        if step.on and day is None
        else ""
    )
    problem = ""
    try:
        found += _on_google(step, day, _known_ids(session, company_id))
    except CalendarUnavailableError as exc:
        problem = f"\n\nI could not read Google Calendar. {exc}"
    found.sort(key=lambda v: v.start)
    about = _asked_about(step, day)
    if not found:
        answer = f"{unread}I found no appointments{about}.{problem}"
    else:
        lines = "\n".join(v.line() for v in found[:MAX_SHOWN])
        answer = f"{unread}Appointments{about}:\n\n{lines}\n\n{_clashes(found)}{problem}"
    return answer, None, [_open_calendar()], [f"Searched the calendar: {len(found)} found"]


def reschedule(session: Session, company_id: UUID, step: PlanStep) -> Resolved:
    now = datetime.now(UTC)
    found = [v for v in _stored(session, company_id, step, None, since=now) if v.end >= now]
    if not found:
        answer = f"I find no upcoming appointment{_asked_about(step, None)}, so I changed nothing."
        return answer, None, [], ["No matching appointment"]
    if len(found) > 1:
        lines = "\n".join(v.line() for v in found[:MAX_SHOWN])
        return f"Which one should move?\n\n{lines}", None, [], ["Several appointments match"]
    return _move(found[0], step)


def _move(visit: Visit, step: PlanStep) -> Resolved:
    window, missing = planned_window(step.on, step.at, step.until, datetime.now(UTC))
    if window is None or missing:
        asked = "Which new day and time for this one? I changed nothing."
        if missing == "passed":
            asked = "That time has passed. Which new day and time? I changed nothing."
        return f"{asked}\n\n{visit.line()}", None, [], ["Awaiting the new time"]
    start, end = window.start_time, window.start_time + (visit.end - visit.start)
    try:
        busy = get_calendar_client().check_free_busy(start, end)
    except CalendarUnavailableError as exc:
        return f"I cannot check your availability, so I changed nothing. {exc}", None, [], ["Calendar unavailable"]
    clash = " Your calendar already has something then." if busy else ""
    when = f"{to_local(start):%A %d %b · %H:%M}–{to_local(end):%H:%M}"
    answer = f"Move this appointment to **{when}**?{clash} Nothing changes until you click.\n\n{visit.line()}"
    query = urlencode(
        {"startTime": start.isoformat(), "endTime": end.isoformat(), "expectStart": visit.start.isoformat()}
    )
    button = ActionButtonData(
        label=f"Move to {to_local(start):%a %d %b %H:%M}",
        actionType="approve_calendar",
        payload=f"/api/calendar/events/{visit.row_id}/move?{query}",
        isPrimary=True,
    )
    return answer, None, [button, _open_calendar()], ["Proposed a new time"]


def _day(raw: str | None) -> date | None:
    try:
        return date.fromisoformat((raw or "").strip())
    except ValueError:
        return None


def _terms(step: PlanStep) -> list[str]:
    return [t for t in (step.place, step.person) if t and t != "self"]


def _asked_about(step: PlanStep, day: date | None) -> str:
    parts = [f" for {shown_name(t)}" for t in _terms(step)]
    return "".join(parts) + (f" on {day:%A %d %b %Y}" if day else "")


def _mentions(terms: Sequence[str], text: str) -> bool:
    return all(words_of(term) <= words_of(text) for term in terms)


def _bounds(day: date | None, since: datetime | None) -> tuple[datetime, datetime]:
    """The stored events looked at: the day asked about (with a margin for the time zone), else the search window."""
    if day is not None:
        midnight = datetime(day.year, day.month, day.day, tzinfo=AMSTERDAM)
        return midnight - timedelta(hours=12), midnight + timedelta(hours=36)
    now = datetime.now(UTC)
    return since or now - WINDOW, now + WINDOW


def _stored(
    session: Session, company_id: UUID, step: PlanStep, day: date | None, since: datetime | None = None
) -> list[Visit]:
    low, high = _bounds(day, since)
    rows = session.scalars(
        select(CalendarEventRow)
        .where(
            CalendarEventRow.company_id == company_id,
            CalendarEventRow.status != "cancelled",
            CalendarEventRow.start_time >= low,
            CalendarEventRow.start_time < high,
        )
        .order_by(CalendarEventRow.start_time)
        .limit(MAX_STORED)
    ).all()
    units = {u.id for u in units_matching(session, company_id, step.place)} if step.place else set()
    others = [t for t in _terms(step) if t != step.place]
    found = []
    for row in rows:
        names = " ".join(str(a.get("displayName") or "") for a in row.attendees or [])
        text = f"{row.title} {row.location or ''} {row.description or ''} {names}"
        about = _mentions(_terms(step), text) or (row.unit_id in units and _mentions(others, text))
        if about and (day is None or row.start_time.astimezone(AMSTERDAM).date() == day):
            found.append(
                Visit(row.title, row.start_time, row.end_time, row.location or "", row.id, row.status == "proposed")
            )
    return found


def _known_ids(session: Session, company_id: UUID) -> set[str]:
    """Google ids of the visits already stored, so one visit is not listed twice."""
    query = select(CalendarEventRow.external_event_id).where(CalendarEventRow.company_id == company_id)
    return {i for i in session.scalars(query) if i}


def _on_google(step: PlanStep, day: date | None, known: set[str]) -> list[Visit]:
    if day is None:
        start, end = datetime.now(UTC) - WINDOW, datetime.now(UTC) + WINDOW
    else:
        start = datetime(day.year, day.month, day.day, tzinfo=AMSTERDAM)
        end = start + timedelta(days=1)
    return [
        Visit(e.title, e.start_time, e.end_time, e.location or "", None)
        for e in get_calendar_client().list_events(start, end)
        if e.id not in known and _mentions(_terms(step), f"{e.title} {e.location or ''} {e.description or ''}")
    ]


def _clashes(found: Sequence[Visit]) -> str:
    pairs = [
        f"• {shown_name(a.title)} and {shown_name(b.title)} on {to_local(b.start):%a %d %b %H:%M}"
        for at, a in enumerate(found)
        for b in found[at + 1 :]
        if b.start < a.end
    ]
    return "These overlap:\n" + "\n".join(pairs[:MAX_SHOWN]) if pairs else "No overlaps between them."


def _open_calendar() -> ActionButtonData:
    return ActionButtonData(label="Open Calendar", actionType="navigate", payload="/calendar", isPrimary=False)
