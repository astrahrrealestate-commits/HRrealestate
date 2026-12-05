"""Dutch time. Every time a person reads is Europe/Amsterdam wall-clock time, never UTC or the server's zone."""

import contextlib
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

AMSTERDAM = ZoneInfo("Europe/Amsterdam")


def to_local(moment: datetime) -> datetime:
    """`moment` in Dutch time. A naive value is read as UTC, which is how every timestamp is stored."""
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(AMSTERDAM)


def resolve_timezone(name: object) -> ZoneInfo:
    """Resolve a company timezone name safely, falling back to Europe/Amsterdam."""
    if isinstance(name, str) and name.strip():
        with contextlib.suppress(ZoneInfoNotFoundError, ValueError):
            return ZoneInfo(name.strip())
    return AMSTERDAM


def as_utc(moment: datetime) -> datetime:
    """Normalize a naive or tz-aware timestamp to UTC."""
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(UTC)


def local_timeline_bounds(now: datetime, tz: ZoneInfo = AMSTERDAM) -> tuple[datetime, datetime, datetime]:
    """Return UTC bounds for (local today 00:00, local tomorrow 00:00, 30 local days ago 00:00)."""
    local_day = as_utc(now).astimezone(tz).date()
    today_start = datetime.combine(local_day, time.min, tzinfo=tz).astimezone(UTC)
    tomorrow_start = datetime.combine(local_day + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
    thirty_days_ago = datetime.combine(local_day - timedelta(days=30), time.min, tzinfo=tz).astimezone(UTC)
    return today_start, tomorrow_start, thirty_days_ago


def timeline_bucket(moment: datetime | None, today_start: datetime, thirty_days_ago: datetime) -> str:
    """Classify a timestamp into 'today', 'past_30d', or 'older'."""
    if not isinstance(moment, datetime):
        return "today"
    ts = as_utc(moment)
    if ts >= today_start:
        return "today"
    if ts >= thirty_days_ago:
        return "past_30d"
    return "older"
