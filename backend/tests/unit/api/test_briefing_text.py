"""The briefing says what changed today (or this week), and keeps the backlog to one honest line.

Before: the daily briefing listed every pending approval and every open urgent case, so it read "373 decisions waiting"
and "the pulse" said the same on the weekly page. A morning brief is about today; the backlog is a number.
"""

from app.api.dashboard.briefing_text import DailyFacts, WeeklyFacts, daily_text, weekly_text


def _daily(**kw: int) -> DailyFacts:
    base = {
        "new_decisions": 0,
        "older_decisions": 0,
        "new_urgent": 0,
        "older_urgent": 0,
        "due_today": 0,
        "brixx_urgent": 0,
    }
    return DailyFacts(**{**base, **kw})


def test_a_busy_backlog_is_one_line_not_the_headline() -> None:
    text = daily_text(_daily(new_decisions=4, older_decisions=369, new_urgent=1, older_urgent=110, due_today=2))
    assert text.headline == "Today: 4 new decisions, 1 new urgent matter, 2 follow-ups due."
    assert "373" not in text.headline
    assert "369 older decisions" in text.summary
    assert text.sentence == "4 new decisions today."


def test_a_quiet_day_still_names_the_backlog_once() -> None:
    text = daily_text(_daily(older_decisions=300, older_urgent=5))
    assert text.headline == "Today: nothing new needs you."
    assert "300 older decisions" in text.summary
    assert "5 older urgent" in text.summary
    assert text.sentence == "Nothing new today; 300 older decisions are waiting."


def test_nothing_at_all() -> None:
    text = daily_text(_daily())
    assert text.headline == "Today: nothing new needs you."
    assert text.sentence == "Nothing new today."
    assert "older" not in text.summary


def test_singular_forms() -> None:
    text = daily_text(_daily(new_decisions=1, new_urgent=0, due_today=1))
    assert text.headline == "Today: 1 new decision, 1 follow-up due."


def test_the_weekly_brief_is_about_the_week_not_the_queue() -> None:
    text = weekly_text(WeeklyFacts(opened=40, resolved=31, decided=58, open_urgent=7, overdue_waits=3, backlog=369))
    assert text.headline == "This week: 40 cases opened, 31 resolved, 58 decisions taken."
    assert "7 urgent matters" in text.summary
    assert "3 overdue replies" in text.summary
    assert "369 decisions" in text.summary
    assert text.sentence == "31 resolved, 58 decided this week; 369 decisions in the backlog."


def test_weekly_with_nothing_urgent_says_so() -> None:
    text = weekly_text(WeeklyFacts(opened=2, resolved=2, decided=1, open_urgent=0, overdue_waits=0, backlog=0))
    assert "No urgent matters" in text.summary
    assert text.sentence == "2 resolved, 1 decided this week."
