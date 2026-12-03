"""Astra on the calendar: find visits and clashes, propose a move the owner clicks, ask only for what is missing
(QA Q166, Q168, Q169, N004)."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api.agent import calendar_step
from app.api.calendar.routes import move_calendar_event
from app.contracts import Intent, PlanStep
from app.core.localtime import AMSTERDAM
from app.db.enums import PersonKind
from app.db.models import Company, Person, Unit
from app.db.models.calendar import CalendarEventRow

pytestmark = pytest.mark.integration
NEW_DAY = (datetime.now(AMSTERDAM) + timedelta(days=22)).date().isoformat()
MONDAY = (datetime.now(AMSTERDAM) + timedelta(days=21)).replace(hour=10, minute=0, second=0, microsecond=0)


@pytest.fixture
def engine(migrated_engine: Engine) -> Engine:
    return migrated_engine


@pytest.fixture
def cid(committed_company: Company) -> UUID:
    return committed_company.id


@pytest.fixture(autouse=True)
def google() -> Iterator[MagicMock]:
    client = MagicMock()
    client.list_events.return_value = []
    client.check_free_busy.return_value = []
    with (
        patch.object(calendar_step, "get_calendar_client", return_value=client),
        patch("app.api.agent.calendar_find.get_calendar_client", return_value=client),
    ):
        yield client


def _event(engine: Engine, cid: UUID, title: str, start: datetime, place: str = "Grutto 53 Bodegraven") -> UUID:
    with Session(engine) as s, s.begin():
        row = CalendarEventRow(
            company_id=cid, title=title, start_time=start, end_time=start + timedelta(hours=1), location=place
        )
        s.add(row)
        s.flush()
        return row.id


def _ask(engine: Engine, cid: UUID, action: str, text: str = "show", **fields: Any) -> calendar_step.Resolved:
    step = PlanStep(
        intent=Intent.calendar, case_id=None, task_ref=None, view=None, text=text, calendar_action=action, **fields
    )
    return calendar_step.resolve_calendar(step, engine, cid)


def test_a_day_is_searched_and_clashes_are_named(engine: Engine, cid: UUID) -> None:
    _event(engine, cid, "Viewing A", MONDAY)
    _event(engine, cid, "Plumber B", MONDAY + timedelta(minutes=30))
    _event(engine, cid, "Other day", MONDAY + timedelta(days=1))
    answer, card, _, _ = _ask(engine, cid, "search", on=MONDAY.date().isoformat())
    assert answer is not None
    assert "Viewing A" in answer
    assert "Other day" not in answer
    assert "overlap" in answer
    assert card is None


def test_a_day_without_clashes_says_so(engine: Engine, cid: UUID) -> None:
    _event(engine, cid, "Viewing A", MONDAY)
    answer = _ask(engine, cid, "search", on=MONDAY.date().isoformat())[0] or ""
    assert "No overlaps" in answer


def test_events_are_found_by_what_they_mention(engine: Engine, cid: UUID) -> None:
    _event(engine, cid, "Viewing A", MONDAY)
    _event(engine, cid, "Lawyer", MONDAY, place="Singel 1")
    answer = _ask(engine, cid, "search", place="Grutto 53")[0] or ""
    assert "Viewing A" in answer
    assert "Lawyer" not in answer


def test_a_move_is_only_proposed_and_the_click_applies_it(engine: Engine, cid: UUID) -> None:
    event_id = _event(engine, cid, "Viewing A", MONDAY)
    answer, card, actions, _ = _ask(engine, cid, "reschedule", place="Grutto 53", on=NEW_DAY, at="15:00")
    assert card is None  # the proposed-visit card would approve the old time
    assert "15:00" in (answer or "")
    with Session(engine) as s:
        assert s.get_one(CalendarEventRow, event_id).start_time == MONDAY
    url = urlsplit(actions[0].payload)
    assert url.path == f"/api/calendar/events/{event_id}/move"
    times = {k: v[0] for k, v in parse_qs(url.query).items()}
    move_calendar_event(str(event_id), times["startTime"], times["endTime"], engine, MagicMock(company_id=cid))
    with Session(engine) as s:
        moved = s.get_one(CalendarEventRow, event_id)
        assert moved.start_time.astimezone(AMSTERDAM).hour == 15
        assert moved.end_time - moved.start_time == timedelta(hours=1)


def _move(event: UUID, cid: UUID, start: str, end: str, engine: Engine, expect: str | None = None) -> Any:
    return move_calendar_event(str(event), start, end, engine, MagicMock(company_id=cid), expect)


@pytest.mark.parametrize(
    ("start", "end", "why"),
    [
        ("2031-01-06T15:00:00", "2031-01-06T16:00:00+01:00", "naive start"),
        ("2031-01-06T15:00:00+01:00", "2031-01-06T16:00:00", "naive end"),
        ("2031-01-06T16:00:00+01:00", "2031-01-06T15:00:00+01:00", "end before start"),
        ("2020-01-06T15:00:00+01:00", "2020-01-06T16:00:00+01:00", "start in the past"),
    ],
)
def test_a_move_with_times_that_cannot_be_right_is_refused(
    engine: Engine, cid: UUID, start: str, end: str, why: str
) -> None:
    event_id = _event(engine, cid, "Viewing A", MONDAY)
    with pytest.raises(HTTPException) as refused:
        _move(event_id, cid, start, end, engine)
    assert refused.value.status_code == 422, why
    with Session(engine) as s:
        assert s.get_one(CalendarEventRow, event_id).start_time == MONDAY


def test_a_move_from_an_old_button_is_refused_after_the_event_changed(engine: Engine, cid: UUID) -> None:
    event_id = _event(engine, cid, "Viewing A", MONDAY)
    later = MONDAY + timedelta(days=2)
    with pytest.raises(HTTPException) as refused:
        _move(
            event_id,
            cid,
            later.isoformat(),
            (later + timedelta(hours=1)).isoformat(),
            engine,
            "2031-01-01T00:00:00+00:00",
        )
    assert refused.value.status_code == 409
    with Session(engine) as s:
        assert s.get_one(CalendarEventRow, event_id).start_time == MONDAY


def test_the_button_carries_the_start_it_was_proposed_for(engine: Engine, cid: UUID) -> None:
    event_id = _event(engine, cid, "Viewing A", MONDAY)
    _, _, actions, _ = _ask(engine, cid, "reschedule", place="Grutto 53", on=NEW_DAY, at="15:00")
    query = {k: v[0] for k, v in parse_qs(urlsplit(actions[0].payload).query).items()}
    assert datetime.fromisoformat(query["expectStart"]) == MONDAY
    _move(event_id, cid, query["startTime"], query["endTime"], engine, query["expectStart"])
    with pytest.raises(HTTPException) as replayed:  # the same button again, after the move
        _move(event_id, cid, query["startTime"], query["endTime"], engine, query["expectStart"])
    assert replayed.value.status_code == 409


def test_another_companys_event_cannot_be_moved(engine: Engine, cid: UUID) -> None:
    event_id = _event(engine, cid, "Viewing A", MONDAY)
    later = MONDAY + timedelta(hours=2)
    with pytest.raises(HTTPException) as refused:
        _move(event_id, UUID(int=7), later.isoformat(), (later + timedelta(hours=1)).isoformat(), engine)
    assert refused.value.status_code == 404


def test_several_matching_appointments_are_asked_about(engine: Engine, cid: UUID) -> None:
    _event(engine, cid, "Viewing A", MONDAY)
    _event(engine, cid, "Viewing B", MONDAY + timedelta(days=1))
    answer, _, actions, _ = _ask(engine, cid, "reschedule", place="Grutto 53", on=NEW_DAY, at="15:00")
    assert "Which one" in (answer or "")
    assert actions == []


def test_nothing_to_move_changes_nothing(engine: Engine, cid: UUID) -> None:
    answer, _, actions, _ = _ask(engine, cid, "reschedule", place="Singel 9", on=NEW_DAY, at="15:00")
    assert "changed nothing" in (answer or "")
    assert actions == []


def test_a_move_without_a_new_time_asks_only_for_it(engine: Engine, cid: UUID) -> None:
    _event(engine, cid, "Viewing A", MONDAY)
    answer, _, actions, _ = _ask(engine, cid, "reschedule", place="Grutto 53")
    assert "Viewing A" in (answer or "")
    assert "new day and time" in (answer or "")
    assert actions == []


@pytest.mark.parametrize(
    ("when", "asked", "not_asked"),
    [
        ({"on": NEW_DAY}, "What time", "Which day"),
        ({"at": "15:00"}, "Which day", "What time"),
        ({}, "Which day and time", "xx-never"),
    ],
)
def test_a_booking_asks_only_for_the_missing_half(
    engine: Engine, cid: UUID, when: dict[str, str], asked: str, not_asked: str
) -> None:
    answer = _ask(engine, cid, "book", "book a visit", person="self", **when)[0] or ""
    assert asked in answer
    assert not_asked not in answer


def test_a_booking_uses_the_planned_day_and_time_not_the_words(engine: Engine, cid: UUID) -> None:
    answer, card, actions, _ = _ask(
        engine, cid, "book", "boek iets", person="self", on=NEW_DAY, at="15:00", until="16:30"
    )
    assert card is not None
    assert "15:00 – 16:30" in (answer or "")
    assert actions[0].actionType == "approve_calendar"
    with Session(engine) as s:
        row = s.get_one(CalendarEventRow, UUID(card.actionId or ""))
        assert row.start_time.astimezone(AMSTERDAM).strftime("%Y-%m-%d %H:%M") == f"{NEW_DAY} 15:00"


@pytest.mark.parametrize(
    "when",
    [
        {"on": "2020-01-06", "at": "10:00"},
        {"on": "not-a-day", "at": "10:00"},
        {"on": NEW_DAY, "at": "25:99"},
    ],
    ids=["passed", "not a date", "not a time"],
)
def test_a_planned_time_that_cannot_be_used_is_asked_again(engine: Engine, cid: UUID, when: dict[str, str]) -> None:
    answer, card, _, _ = _ask(engine, cid, "book", "book", person="self", **when)
    assert card is None
    assert "Which day" in (answer or "") or "What time" in (answer or "")


def test_an_end_before_the_start_is_one_hour_long(engine: Engine, cid: UUID) -> None:
    answer, card, _, _ = _ask(engine, cid, "book", "book", person="self", on=NEW_DAY, at="15:00", until="14:00")
    assert card is not None
    assert "15:00 – 16:00" in (answer or "")


def _contact(engine: Engine, cid: UUID, name: str, trade: str | None, kind: PersonKind = PersonKind.contractor) -> None:
    with Session(engine) as s, s.begin():
        s.add(Person(company_id=cid, kind=kind, display_name=name, trade=trade, valid_from=date(2026, 1, 1)))


def test_a_trade_finds_the_one_contact_of_that_trade(engine: Engine, cid: UUID) -> None:
    _contact(engine, cid, "Jan de Vries", "loodgieter")
    _contact(engine, cid, "Els Smit", "elektricien")
    answer, card, _, _ = _ask(engine, cid, "book", "book", trade="loodgieter", on=NEW_DAY, at="10:00")
    assert card is not None
    assert "Jan de Vries" in (answer or "")


def test_two_contacts_of_one_trade_are_asked_about(engine: Engine, cid: UUID) -> None:
    _contact(engine, cid, "Jan de Vries", "loodgieter")
    _contact(engine, cid, "Piet Pijp", "Loodgieter")
    answer, card, _, _ = _ask(engine, cid, "book", "book", trade="loodgieter", on=NEW_DAY, at="10:00")
    assert card is None
    assert "Which one" in (answer or "")
    assert "Jan de Vries" in (answer or "")


def test_a_trade_nobody_has_is_said(engine: Engine, cid: UUID) -> None:
    _contact(engine, cid, "Els Smit", "elektricien")
    _contact(engine, cid, "Tenant Tim", "loodgieter", PersonKind.tenant)
    answer, card, _, _ = _ask(engine, cid, "book", "book", trade="loodgieter", on=NEW_DAY, at="10:00")
    assert card is None
    assert "loodgieter" in (answer or "")
    assert "booked nothing" in (answer or "")


def test_a_search_never_reads_another_companys_events(engine: Engine, cid: UUID) -> None:
    with Session(engine) as s, s.begin():
        other = Company(name="Other BV")
        s.add(other)
        s.flush()
        other_id = other.id
    _event(engine, other_id, "Secret viewing", MONDAY)
    answer = _ask(engine, cid, "search", place="Grutto 53")[0] or ""
    assert "Secret viewing" not in answer
    with Session(engine) as s, s.begin():
        s.delete(s.scalars(select(CalendarEventRow).where(CalendarEventRow.company_id == other_id)).one())
        s.delete(s.get_one(Company, other_id))


def test_a_day_that_is_not_a_date_is_said_not_silently_dropped(engine: Engine, cid: UUID) -> None:
    _event(engine, cid, "Viewing A", MONDAY)
    answer = _ask(engine, cid, "search", place="Grutto 53", on="2026-02-30")[0] or ""
    assert "could not read the day" in answer
    assert "Viewing A" in answer


def test_a_visit_nobody_confirmed_is_marked_as_proposed(engine: Engine, cid: UUID) -> None:
    row_id = _event(engine, cid, "Viewing A", MONDAY)
    with Session(engine) as s, s.begin():
        s.get_one(CalendarEventRow, row_id).status = "proposed"
    assert "(proposed)" in (_ask(engine, cid, "search", place="Grutto 53")[0] or "")


def test_events_far_outside_the_window_are_not_listed(engine: Engine, cid: UUID) -> None:
    _event(engine, cid, "Ancient visit", MONDAY - timedelta(days=500))
    _event(engine, cid, "Viewing A", MONDAY)
    answer = _ask(engine, cid, "search", place="Grutto 53")[0] or ""
    assert "Ancient visit" not in answer
    assert "Viewing A" in answer


def _unit(engine: Engine, cid: UUID, address: str) -> None:
    with Session(engine) as s, s.begin():
        s.add(Unit(company_id=cid, label=address, address=address, valid_from=date(2026, 1, 1)))


def test_a_viewing_with_nobody_invited_does_not_call_the_owner_a_focus_block(engine: Engine, cid: UUID) -> None:
    _unit(engine, cid, "Grutto 53 Bodegraven")
    answer, card, _, _ = _ask(engine, cid, "book", "viewing", place="Grutto 53", on=NEW_DAY, at="15:00")
    assert card is not None
    assert "Focus Block" not in (answer or "") + (card.title or "")
    assert "Internal" not in (answer or "") + (card.title or "")
    assert "Grutto 53" in (answer or "")


def test_asking_for_the_time_names_only_what_is_known(engine: Engine, cid: UUID) -> None:
    _unit(engine, cid, "Grutto 53 Bodegraven")
    answer = _ask(engine, cid, "book", "viewing", place="Grutto 53", on=NEW_DAY)[0] or ""
    assert "What time" in answer
    assert "Focus Block" not in answer
    assert "Grutto 53" in answer


def test_a_block_of_the_owners_own_time_says_so(engine: Engine, cid: UUID) -> None:
    answer, card, _, _ = _ask(engine, cid, "book", "review", person="self", on=NEW_DAY, at="15:00")
    assert card is not None
    assert "your own time" in (answer or "").lower()
