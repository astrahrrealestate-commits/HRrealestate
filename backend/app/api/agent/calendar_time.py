"""The day and time of a booking or a move, as the planner read them from the owner's message (`on`, `at`, `until`).
Code only validates: a day that does not exist, a time of day that is not one, or a start already in the past is the
same as not stated, and the owner is asked. A time is never guessed."""

from datetime import date, datetime, time, timedelta
from typing import Literal

from app.core.localtime import AMSTERDAM
from app.llm.agents.calendar import ExtractedTimeWindow

Missing = Literal["day", "time", "both", "passed"]
DEFAULT_LENGTH = timedelta(hours=1)


def parse_day(raw: str | None) -> date | None:
    try:
        return date.fromisoformat((raw or "").strip())
    except ValueError:
        return None


def parse_clock(raw: str | None) -> time | None:
    text = (raw or "").strip()
    if len(text) != len("HH:MM"):  # time.fromisoformat also takes "1500" and "15:00:30"
        return None
    try:
        return time.fromisoformat(text)
    except ValueError:
        return None


def planned_window(
    on: str | None, at: str | None, until: str | None, now: datetime
) -> tuple[ExtractedTimeWindow | None, Missing | None]:
    """(window, None) when the plan gave a usable start, else (None, what to ask for). An `until` that is not after
    the start leaves the visit at the default length."""
    day, start_at = parse_day(on), parse_clock(at)
    if day is None or start_at is None:
        return None, "both" if day is None and start_at is None else "day" if day is None else "time"
    start = datetime.combine(day, start_at, tzinfo=AMSTERDAM)
    if start < now:
        return None, "passed"
    end_at = parse_clock(until)
    end = datetime.combine(day, end_at, tzinfo=AMSTERDAM) if end_at and end_at > start_at else start + DEFAULT_LENGTH
    return ExtractedTimeWindow(start, end, f"{start:%A %H:%M}", confidence=1.0), None
