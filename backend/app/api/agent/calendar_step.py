"""The Super Agent's `calendar` step (concierge/v14): look visits up, or propose one for the owner to approve.

The planner says which, and who and where as the owner named them. Names are found in the company's own rows; what is
not found is said and nothing is booked. Every id and invitee comes from those rows, never from the model.
"""

import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api.agent import calendar_find
from app.api.agent.calendar_match import open_case_on
from app.api.agent.calendar_time import DEFAULT_LENGTH, parse_clock, parse_day, planned_window
from app.api.agent.cards import ActionButtonData, PreviewCardData
from app.api.agent.verify import MAX_SUGGESTED, close_matches, which_one
from app.channels.calendar import CalendarUnavailableError, TimeSlot, get_calendar_client
from app.contracts import Channel, PlanStep
from app.core.localtime import AMSTERDAM, to_local
from app.db.enums import PersonKind
from app.db.models import Case, ChannelIdentity, Person, Unit
from app.db.models.calendar import CalendarEventRow
from app.llm.agents.calendar import propose_calendar_event
from app.pipeline.concierge_proposals import _extract_owner_emails
from app.pipeline.concierge_sanitize import shown_name
from app.pipeline.named_records import people_matching, people_of_trade, units_matching

OWN_TIME = "self"  # the plan's `person` for a block of the owner's own time
LOOK_OR_BOOK = (
    "Would you like me to show your upcoming visits, or help book a new one? "
    "Pick an option below, or let me know who it's with, which property, and when."
)
WHICH_DAY = "Which day works best for the visit{who} at {where}? Pick an open date below or tell me your preference."
WHAT_TIME = "What time works best for the visit{who} at {where}? Pick an open slot below or share another time."
WHICH_DAY_TIME = "Which day and time works best for the visit{who} at {where}? Let me know and I'll get it lined up."
PASSED = "That slot has already passed. Which day and time works better for the visit{who} at {where}?"
ASK = {"day": WHICH_DAY, "time": WHAT_TIME, "both": WHICH_DAY_TIME, "passed": PASSED}
WHO_AND_WHEN = "Who should this visit be with (or which property), and what day and time works best?"
NOT_ON_FILE = (
    "I couldn't find “{name}” in your contacts yet, so I booked nothing for now. "
    "Could you share the name as it appears on file or type their email address directly?"
)

Resolved = tuple[str | None, PreviewCardData | None, list[ActionButtonData], list[str]]


def resolve_calendar(step: PlanStep, engine: Engine, company_id: UUID, *, owner_query: str = "") -> Resolved:
    if step.calendar_action is None:
        return (
            LOOK_OR_BOOK,
            None,
            [
                ActionButtonData(
                    label="Show upcoming visits",
                    actionType="query",
                    payload="Show my upcoming calendar visits",
                    isPrimary=True,
                ),
                ActionButtonData(
                    label="Book a visit",
                    actionType="query",
                    payload="Book a calendar visit",
                    isPrimary=False,
                ),
            ],
            ["Awaiting appointment details"],
        )
    with Session(engine) as session:
        if step.calendar_action == "show":
            return _upcoming(session, company_id)
        if step.calendar_action == "search":
            return calendar_find.search(session, company_id, step)
        if step.calendar_action == "reschedule":
            return calendar_find.reschedule(session, company_id, step)
        return _propose(session, company_id, step, owner_query=owner_query)


def _missing(name: str, known: list[str]) -> Resolved:
    shown = shown_name(name)
    answer = NOT_ON_FILE.format(name=shown) + close_matches(shown, known, "en")
    return answer, None, [], ["Name not found in your records"]


def _addresses(session: Session, company_id: UUID) -> list[str]:
    units = session.scalars(select(Unit).where(Unit.company_id == company_id, Unit.valid_to.is_(None))).all()
    return [u.address or u.label for u in units if u.address or u.label]


def _names(session: Session, company_id: UUID) -> list[str]:
    people = session.scalars(select(Person).where(Person.company_id == company_id, Person.valid_to.is_(None))).all()
    return [p.display_name for p in people if p.display_name and p.kind != PersonKind.other]


def _propose(session: Session, company_id: UUID, step: PlanStep, *, owner_query: str = "") -> Resolved:
    own_time = step.person == OWN_TIME
    named_person = None if own_time else step.person
    typed_emails = [] if own_time else _extract_owner_emails(owner_query)
    units = units_matching(session, company_id, step.place) if step.place else []
    if step.place and len(units) != 1:
        if units:
            return _ambiguous([u.address or u.label for u in units], step.text)
        return _missing(step.place, _addresses(session, company_id))
    people = people_matching(session, company_id, named_person) if named_person else []
    if named_person and len(people) != 1:
        if people:
            return _ambiguous([p.display_name for p in people], step.text)
        if not typed_emails:
            return _missing(named_person, _names(session, company_id))
    if step.trade and not people and not typed_emails:  # "the plumber": the contacts whose recorded trade it is
        people = people_of_trade(session, company_id, step.trade)
        if len(people) != 1:
            return (
                _ambiguous([p.display_name for p in people], step.text)
                if people
                else _missing(step.trade, _trades(session, company_id))
            )
    if not units and not people and not typed_emails and not own_time:
        return WHO_AND_WHEN, None, [], ["Awaiting appointment details"]
    guest_name = shown_name(named_person) if (named_person and not people and typed_emails) else None
    return _book(
        session,
        company_id,
        step,
        units[0] if units else None,
        people[0] if people else None,
        guest_emails=typed_emails,
        guest_name=guest_name,
    )


def _trades(session: Session, company_id: UUID) -> list[str]:
    people = session.scalars(select(Person).where(Person.company_id == company_id, Person.valid_to.is_(None))).all()
    return sorted({p.trade for p in people if p.trade and p.kind != PersonKind.other})


def _ambiguous(labels: list[str], step_text: str | None = None) -> Resolved:
    shown = [shown_name(lbl) for lbl in labels[:MAX_SUGGESTED] if shown_name(lbl)]
    base = " ".join((step_text or "Book visit").split())[:60]
    btns = [
        ActionButtonData(
            label=lbl[:45],
            actionType="query",
            payload=f"{base} ({lbl})",
            isPrimary=(idx == 0),
        )
        for idx, lbl in enumerate(shown)
    ]
    return which_one(labels[:MAX_SUGGESTED], "en"), None, btns, ["Several records match that name"]


_WORK_HOURS = (9, 10, 11, 13, 14, 15, 16)
_CONNECTIONS_BUTTON = ActionButtonData(
    label="Connect Google in Connections",
    actionType="navigate",
    payload="/settings?group=channels",
    isPrimary=True,
)


def _aware_local(dt: datetime) -> datetime:
    return dt.astimezone(AMSTERDAM) if dt.tzinfo else dt.replace(tzinfo=AMSTERDAM)


def _is_slot_free(start: datetime, end: datetime, busy: list[TimeSlot]) -> bool:
    return all(start >= _aware_local(slot.end_time) or end <= _aware_local(slot.start_time) for slot in busy)


def _candidate_starts(step: PlanStep, missing: str | None, now_utc: datetime) -> list[datetime]:
    """Candidate Amsterdam-time appointment starts for `missing`, never in the past."""
    now_local = now_utc.astimezone(AMSTERDAM)
    cutoff = now_local + timedelta(minutes=15)
    if missing == "time" and (day := parse_day(step.on)):
        return [
            dt for h in _WORK_HOURS if (dt := datetime(day.year, day.month, day.day, h, 0, tzinfo=AMSTERDAM)) > cutoff
        ]
    if missing == "day" and (clock := parse_clock(step.at)):
        starts: list[datetime] = []
        for offset in range(14):
            d = now_local.date() + timedelta(days=offset)
            if d.weekday() < 5 and (dt := datetime.combine(d, clock, tzinfo=AMSTERDAM)) > cutoff:
                starts.append(dt)
        return starts
    starts = []
    for offset in range(12):
        d = now_local.date() + timedelta(days=offset)
        if d.weekday() < 5:
            for h in _WORK_HOURS:
                if (dt := datetime(d.year, d.month, d.day, h, 0, tzinfo=AMSTERDAM)) > cutoff:
                    starts.append(dt)
    return starts


def _booking_target(contractor_name: str | None, own_time: bool, addr: str) -> str:
    has_addr = bool(addr and addr != "HR Real Estate / General")
    if contractor_name and has_addr:
        return f"visit with {contractor_name} at {addr}"
    if contractor_name:
        return f"visit with {contractor_name}"
    if own_time:
        return f"own time at {addr}" if has_addr else "own time"
    return f"visit at {addr}" if has_addr else "visit"


def _open_slot_buttons(
    step: PlanStep,
    missing: str | None,
    contractor_name: str | None,
    own_time: bool,
    addr: str,
) -> list[ActionButtonData]:
    """Query Google Calendar availability for real open slots; raises `CalendarUnavailableError` when disconnected."""
    candidates = _candidate_starts(step, missing, datetime.now(UTC))
    if not candidates:
        return []
    busy = get_calendar_client().check_free_busy(min(candidates), max(candidates) + DEFAULT_LENGTH)
    free = [s for s in candidates if _is_slot_free(s, s + DEFAULT_LENGTH, busy)]
    if missing == "time":
        chosen = free[:3]
    else:
        chosen, seen_days = [], set()
        for slot in free:
            if slot.date() not in seen_days:
                chosen.append(slot)
                seen_days.add(slot.date())
                if len(chosen) == 3:
                    break
        for slot in free:
            if len(chosen) == 3:
                break
            if slot not in chosen:
                chosen.append(slot)
    target = _booking_target(contractor_name, own_time, addr)
    return [
        ActionButtonData(
            label=f"{s:%a %d %b · %H:%M}",
            actionType="query",
            payload=f"Book {target} on {s:%Y-%m-%d} at {s:%H:%M}",
            isPrimary=(idx == 0),
        )
        for idx, s in enumerate(chosen)
    ]


def invitee_label(name: str | None, trade: str | None) -> str:
    """How a matched contact is named in the answer; a name screened away entirely still names someone."""
    if not name:
        return "your contact"
    return f"{name} ({shown_name(trade).capitalize()})" if trade else name


def _book(
    session: Session,
    company_id: UUID,
    step: PlanStep,
    target_unit: Unit | None,
    matched_c: Person | None,
    *,
    guest_emails: Sequence[str] = (),
    guest_name: str | None = None,
) -> Resolved:
    target_case: Case | None = open_case_on(session, company_id, target_unit) if target_unit else None
    is_block = matched_c is None and target_unit is None and not guest_emails
    addr = (target_unit.address or target_unit.label) if target_unit else "HR Real Estate / General"
    own_time = step.person == OWN_TIME
    name = shown_name(matched_c.display_name) if matched_c else None
    contractor_name = (
        invitee_label(name, matched_c.trade)
        if matched_c
        else (guest_name or (guest_emails[0].split("@", 1)[0] if guest_emails else None))
    )
    with_whom = f" with {contractor_name}" if contractor_name else (" for your own time" if own_time else "")

    contractor_email: str | None = None
    if matched_c:
        c_ident = session.scalars(
            select(ChannelIdentity)
            .where(
                ChannelIdentity.company_id == company_id,
                ChannelIdentity.person_id == matched_c.id,
                ChannelIdentity.channel == Channel.gmail,
                ChannelIdentity.valid_to.is_(None),
            )
            .limit(1)
        ).first()
        if c_ident and c_ident.identity:
            contractor_email = str(c_ident.identity).strip()

    all_emails: list[str] = []
    seen_lower: set[str] = set()
    for addr_item in [contractor_email, *guest_emails]:
        if addr_item and addr_item.lower() not in seen_lower:
            seen_lower.add(addr_item.lower())
            all_emails.append(addr_item)
    primary_email = all_emails[0] if all_emails else None

    event_type = (
        "contractor_repair"
        if (matched_c and matched_c.kind == PersonKind.contractor)
        else ("focus_block" if is_block else "meeting")
    )

    window, missing = planned_window(step.on, step.at, step.until, datetime.now(UTC))
    if window is None or missing:
        try:
            slot_buttons = _open_slot_buttons(step, missing, contractor_name, own_time, addr)
        except CalendarUnavailableError as exc:
            return (
                f"I cannot check your availability or book yet. {exc}",
                None,
                [_CONNECTIONS_BUTTON],
                ["Google Calendar unavailable"],
            )
        asked = ASK[missing or "both"]
        return (
            asked.format(who=with_whom, where=addr),
            None,
            slot_buttons,
            ["Awaiting appointment time"],
        )
    try:
        proposal = propose_calendar_event(
            message_text=step.text or "",
            window=window,
            property_address=addr,
            calendar_client=get_calendar_client(),
            contractor_name=contractor_name,
            contractor_email=primary_email,
            lockbox_pin=getattr(target_unit, "lockbox_code", None),
        )
    except CalendarUnavailableError as exc:
        return (
            f"I cannot check your availability or book. {exc}",
            None,
            [_CONNECTIONS_BUTTON],
            ["Google Calendar unavailable"],
        )

    is_personal = own_time or (contractor_name is None and target_unit is None and not all_emails)
    raw_note = " ".join((step.text or "").split()).strip()
    clean_note = re.sub(
        r"^(?:book\s+(?:a\s+)?calendar(?:\s+event)?\s*(?:for\s+me\s*)?|remind(?:\s+me)?\s*(?:that\s*)?|i\s+have\s+to\s+)",
        "",
        raw_note,
        flags=re.I,
    ).strip(" .:-")
    summary_note = (clean_note[:160] or raw_note[:160] or proposal.notes or "").strip()

    if contractor_name:
        title = proposal.title
    elif is_personal and summary_note:
        title = summary_note[:72].rstrip(" .")
    elif own_time:
        title = f"Own time · {addr}"
    else:
        title = f"Visit · {addr}"

    event_notes = summary_note if (is_personal and summary_note) else proposal.notes

    # Persist proposed event in DB
    evt_row = CalendarEventRow(
        company_id=company_id,
        case_id=target_case.id if target_case else None,
        unit_id=target_unit.id if target_unit else None,
        title=title,
        description=event_notes,
        start_time=proposal.start_time,
        end_time=proposal.end_time,
        location=addr,
        status="proposed",
        event_type=event_type,
        attendees=[
            {
                "email": addr_item,
                "displayName": contractor_name if (idx == 0 and contractor_name) else addr_item.split("@", 1)[0],
            }
            for idx, addr_item in enumerate(all_emails)
        ],
        lockbox_code=None if is_personal else proposal.lockbox_code,
    )
    session.add(evt_row)
    session.commit()

    start_str = to_local(proposal.start_time).strftime("%A, %b %d at %H:%M")
    end_str = to_local(proposal.end_time).strftime("%H:%M")
    time_window_str = f"{start_str} – {end_str}"

    if is_personal:
        access_line = ""
        lockbox_line = ""
    elif proposal.lockbox_code:
        access_line = f"• **Lockbox Access**: #{proposal.lockbox_code}\n\n"
        lockbox_line = f"Lockbox: #{proposal.lockbox_code}\n"
    else:
        access_line = "• **Access**: Tenant present / direct access\n\n"
        lockbox_line = "Lockbox: None (Tenant access)\n"

    invite = f"Invite to: {', '.join(all_emails)}" if all_emails else "No invitation is sent to anyone"
    what = (
        f"an appointment for **{contractor_name}**"
        if contractor_name
        else (
            f"your reminder **{title}**"
            if (is_personal and summary_note)
            else ("a block of your own time" if own_time else "an appointment")
        )
    )
    status_note = f"collision: {proposal.conflict_reason}" if proposal.has_conflict else "no calendar conflicts"
    note_bullet = f"• **Note**: {event_notes}\n" if (is_personal and event_notes) else ""
    place_part = f" at **{addr}**" if not is_personal else ""
    ans = (
        f"All set — I checked your calendar and prepared {what}{place_part} for **{time_window_str}**.\n\n"
        f"• **Status**: Proposed ({status_note})\n"
        f"{note_bullet}"
        f"{access_line}"
        f"• {invite}\n\n"
        f"Whenever you're ready, tap **Approve & Add to Google Calendar** below to add it."
    )

    who_line = f"Contractor: {contractor_name}\n" if contractor_name else ""
    notes_line = f"Notes: {event_notes}\n" if (is_personal and event_notes) else ""
    preview_card = PreviewCardData(
        type="calendar_item",
        badgeLabel="GOOGLE CALENDAR",
        unitLabel=title if is_personal else addr,
        title=f"{contractor_name.split()[0]} Visit · {addr}" if contractor_name else title,
        subtitle=time_window_str,
        body=f"{who_line}{invite}\nTime: {time_window_str}\n{lockbox_line}{notes_line or f'Notes: {proposal.notes}'}",
        dueDate=time_window_str,
        contractor=contractor_name,
        status="proposed",
        actionId=str(evt_row.id),
        caseId=str(target_case.id) if target_case else None,
        targetUrl=f"/calendar?event={evt_row.id}",
    )

    actions = [
        ActionButtonData(
            label="Approve & Add to Google Calendar",
            actionType="approve_calendar",
            payload=f"/api/calendar/events/{evt_row.id}/approve",
            isPrimary=True,
        ),
        ActionButtonData(
            label="View Calendar",
            actionType="navigate",
            payload="/calendar",
            isPrimary=False,
        ),
    ]
    conflict_summary = (
        f"Collision detected: {proposal.conflict_reason}"
        if proposal.has_conflict
        else "Checked calendar for busy slots (0 conflicts detected)"
    )
    steps = [
        "Parsed appointment timing and contractor details",
        conflict_summary,
        "Generated 1-click scheduling card",
    ]
    return ans, preview_card, actions, steps


def _upcoming(session: Session, company_id: UUID) -> Resolved:
    events = session.scalars(
        select(CalendarEventRow)
        .where(CalendarEventRow.company_id == company_id, CalendarEventRow.status != "cancelled")
        .order_by(CalendarEventRow.start_time.asc())
    ).all()

    event_lines: list[str] = []
    for e in events[:5]:
        date_lbl = to_local(e.start_time).strftime("%a %b %d · %H:%M")
        loc = shown_name(e.location or "") or "no location set"  # an invite's words are whoever sent it
        st_badge = f"[{e.status.upper()}]"
        event_lines.append(f"• **{shown_name(e.title)}** ({st_badge})\n  {date_lbl} at {loc}")

    live_count = 0
    calendar_problem = ""
    try:
        client = get_calendar_client()
        win_start = datetime.now(UTC)
        win_end = win_start + timedelta(days=14)
        for ev in client.list_events(win_start, win_end)[:8]:
            live_count += 1
            date_lbl = to_local(ev.start_time).strftime("%a %b %d · %H:%M")
            loc = shown_name(ev.location or "") or "no location set"
            event_lines.append(f"• **{shown_name(ev.title)}** ([GOOGLE CALENDAR])\n  {date_lbl} at {loc}")
    except CalendarUnavailableError as exc:
        calendar_problem = str(exc)

    if event_lines:
        sched_text = "\n".join(event_lines[:10])
        ans = f"Here are your upcoming scheduled visits and appointments:\n\n{sched_text}"
    else:
        ans = (
            "I found no appointments in EstateOS."
            if calendar_problem
            else "You have no upcoming appointments booked on your calendar."
        )
    if calendar_problem:
        ans += f"\n\nI could not read Google Calendar. {calendar_problem}"

    actions = [
        ActionButtonData(
            label="Open Calendar",
            actionType="navigate",
            payload="/calendar",
            isPrimary=True,
        )
    ]
    steps = [
        "Queried scheduled property visits and Google Calendar",
        f"Retrieved {len(events)} DB appointments; Google Calendar could not be read"
        if calendar_problem
        else f"Retrieved {len(events)} DB and {live_count} Google Calendar appointments",
    ]
    return ans, None, actions, steps
