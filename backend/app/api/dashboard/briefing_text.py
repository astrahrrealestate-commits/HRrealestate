"""The wording of the daily and weekly briefing, from counts only. Pure.

A morning brief is about today: what arrived, what is urgent that is new, what is due. The backlog (everything older
that still waits) is one number in one sentence, never the headline: an owner with 370 old drafts must still be able
to see that 4 things are new. The weekly brief is about the week: opened, resolved, decided, what is still urgent.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class DailyFacts:
    new_decisions: int  # drafts that came up in the last 24 hours
    older_decisions: int  # drafts still waiting from before that
    new_urgent: int  # urgent cases opened in the last 24 hours
    older_urgent: int  # urgent cases still open from before that
    due_today: int  # follow-ups (waits, tasks) due by the end of today
    brixx_urgent: int  # BRIXX items flagged urgent


@dataclass(frozen=True)
class WeeklyFacts:
    opened: int
    resolved: int
    decided: int
    open_urgent: int
    overdue_waits: int
    backlog: int  # decisions waiting now


@dataclass(frozen=True)
class BriefingText:
    headline: str
    sentence: str  # the one line the dashboard shows
    summary: str  # the memo under "Breakdown"


def _n(count: int, noun: str, many: str | None = None) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {many or noun + 's'}"


def daily_text(f: DailyFacts) -> BriefingText:
    new_urgent = f.new_urgent + f.brixx_urgent
    parts = [
        _n(f.new_decisions, "new decision") if f.new_decisions else "",
        f"{_n(new_urgent, 'new urgent matter')}" if new_urgent else "",
        f"{_n(f.due_today, 'follow-up')} due" if f.due_today else "",
    ]
    today = ", ".join(p for p in parts if p)
    headline = f"Today: {today}." if today else "Today: nothing new needs you."

    backlog = []
    if f.older_decisions:
        backlog.append(f"{_n(f.older_decisions, 'older decision')} still waiting")
    if f.older_urgent:
        backlog.append(f"{f.older_urgent} older urgent matters open")
    summary = headline if not backlog else f"{headline} Backlog: {'; '.join(backlog)}."

    if f.new_decisions:
        sentence = f"{_n(f.new_decisions, 'new decision')} today."
    elif f.older_decisions:
        verb = "is" if f.older_decisions == 1 else "are"
        sentence = f"Nothing new today; {_n(f.older_decisions, 'older decision')} {verb} waiting."
    else:
        sentence = "Nothing new today."
    return BriefingText(headline, sentence, summary)


def weekly_text(f: WeeklyFacts) -> BriefingText:
    headline = f"This week: {_n(f.opened, 'case')} opened, {f.resolved} resolved, {_n(f.decided, 'decision')} taken."
    urgent = f"{_n(f.open_urgent, 'urgent matter')} still open" if f.open_urgent else "No urgent matters open"
    waits = (
        f"{_n(f.overdue_waits, 'overdue reply', 'overdue replies')} from others"
        if f.overdue_waits
        else "no overdue replies"
    )
    backlog = f"{_n(f.backlog, 'decision')} in the backlog" if f.backlog else "no decisions waiting"
    summary = f"{headline} {urgent}; {waits}; {backlog}."
    sentence = f"{f.resolved} resolved, {f.decided} decided this week"
    sentence += f"; {_n(f.backlog, 'decision')} in the backlog." if f.backlog else "."
    return BriefingText(headline, sentence, summary)
