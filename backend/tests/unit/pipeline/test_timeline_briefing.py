"""Unit tests for timeline-bucketed briefing facts and date-browse message filtering."""

from __future__ import annotations

from datetime import UTC, date, datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.api.agent.portfolio_facts import PortfolioSnapshot, render_portfolio_facts
from app.context.selection import render_case_lines
from app.core.localtime import AMSTERDAM, local_timeline_bounds, timeline_bucket
from app.llm.agents.briefing import BriefingFacts, briefing_prompt, fallback_briefing, render_text
from app.llm.agents.owner_qa import CaseBrief
from app.superagent import lookups
from app.superagent.research_base import RESEARCH_RULES, SuperAgentDeps
from app.tools.message_rag.search import _filter_conditions
from app.tools.query_agent.prompt import QUERY_AGENT_SYSTEM_PROMPT


def test_local_timeline_bounds_and_bucket_respect_amsterdam_midnight() -> None:
    # 2026-12-05 13:00 CET (UTC+1) -> local midnight is 2026-12-04 23:00 UTC
    now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    today_start, tomorrow_start, thirty_days_ago = local_timeline_bounds(now, AMSTERDAM)
    assert today_start == datetime(2026, 12, 4, 23, 0, tzinfo=UTC)
    assert tomorrow_start == datetime(2026, 12, 5, 23, 0, tzinfo=UTC)
    assert thirty_days_ago == datetime(2026, 11, 4, 23, 0, tzinfo=UTC)

    # 2026-12-05 00:30 CET is 2026-12-04 23:30 UTC -> belongs to today
    assert timeline_bucket(datetime(2026, 12, 4, 23, 30, tzinfo=UTC), today_start, thirty_days_ago) == "today"
    # 2026-12-04 23:59 CET is 2026-12-04 22:59 UTC -> belongs to past_30d
    assert timeline_bucket(datetime(2026, 12, 4, 22, 59, tzinfo=UTC), today_start, thirty_days_ago) == "past_30d"
    # Older than 30 local days -> older
    assert timeline_bucket(datetime(2026, 11, 4, 22, 59, tzinfo=UTC), today_start, thirty_days_ago) == "older"


def test_briefing_prompt_and_fallback_include_timeline_section() -> None:
    facts = BriefingFacts(
        kind="daily",
        day_label="Sat 05 Dec",
        timeline_overview=[
            "Today: 4 inbound mail(s), 2 new case(s) (1 urgent), 1 approval(s), 1 task(s) due",
            "Past 30 days (1-30d ago): 3 urgent open case(s), 5 approval(s) waiting",
            "Older backlog (>30d ago): 850 open case(s) (95 urgent), 340 approval(s) waiting",
        ],
        urgent=["[today][emergency] Jan · maintenance: Boiler leak"],
    )
    prompt = briefing_prompt(facts)
    assert "## Timeline" in prompt
    assert "Today: 4 inbound mail(s)" in prompt

    fb = fallback_briefing(facts)
    rendered = render_text(facts, fb)
    assert "*Timeline*" in rendered
    assert "Older backlog (>30d ago)" in rendered
    assert "*Urgent*" in rendered


def test_messages_filtered_uses_date_browse_limit_and_skips_rerank_for_generic_query() -> None:
    deps = SuperAgentDeps(MagicMock(), MagicMock(), uuid4(), None)
    with (
        patch("app.superagent.lookups.search_messages", return_value=[]) as mock_search,
        patch("app.superagent.lookups.rerank_hits") as mock_rerank,
    ):
        text, count = lookups.messages_filtered(
            deps, "all mails today", date_from="2026-12-05", date_to="2026-12-05"
        )
    assert (text, count) == ("", 0)
    assert mock_search.call_args.args[2] == ""
    assert mock_search.call_args.kwargs["limit"] == lookups.DATE_BROWSE_LIMIT
    assert mock_search.call_args.kwargs["tz"] == AMSTERDAM
    mock_rerank.assert_not_called()


def test_messages_filtered_keeps_topic_query_and_rerank() -> None:
    deps = SuperAgentDeps(MagicMock(), MagicMock(), uuid4(), None)
    with (
        patch("app.superagent.lookups.search_messages", return_value=[]) as mock_search,
        patch("app.superagent.lookups.rerank_hits", return_value=[]) as mock_rerank,
    ):
        lookups.messages_filtered(deps, "boiler leak quote", date_from="2026-12-01", date_to="2026-12-05")
    assert mock_search.call_args.args[2] == "boiler leak quote"
    mock_rerank.assert_called_once()


def test_filter_conditions_convert_local_dates_to_utc_bounds() -> None:
    conds = _filter_conditions(
        uuid4(),
        date_from=date(2026, 12, 5),
        date_to=date(2026, 12, 5),
        tz=ZoneInfo("Europe/Amsterdam"),
    )
    # company_id + last_sent_at >= + first_sent_at <
    assert len(conds) == 3
    compiled_strs = [str(c.compile(compile_kwargs={"literal_binds": True})) for c in conds[1:]]
    assert "2026-12-04 23:00:00" in compiled_strs[0]
    assert "2026-12-05 23:00:00" in compiled_strs[1]


def test_portfolio_facts_and_case_lines_include_timeline_tags() -> None:
    snap = PortfolioSnapshot(
        total_open=903,
        open_by_category={"maintenance": 300},
        total_needs_reply=120,
        needs_reply_by_category={"maintenance": 50},
        awaiting_reply_case_ids=frozenset(),
        pending_approvals=374,
        overdue_tasks=4,
        overdue_waits=9,
        inbound_mails_today=6,
        open_today=3,
        urgent_today=1,
        approvals_today=2,
        open_past_30d=25,
        urgent_past_30d=7,
        approvals_past_30d=18,
        open_older=875,
        urgent_older=103,
        approvals_older=354,
    )
    rendered = render_portfolio_facts(snap)
    assert "Timeline split (company timezone):" in rendered
    assert "Today: 6 inbound mails, 3 new open cases (1 urgent), 2 approvals waiting" in rendered

    briefs = [
        CaseBrief(uuid4(), "Sanne · 12-2 (maintenance)", "open", "emergency", "Leak", True, age_bucket="today"),
        CaseBrief(uuid4(), "Old · 1-A (finance)", "open", "high", "Old", False, age_bucket="older"),
    ]
    lines = render_case_lines(briefs)
    assert "| today | awaiting_reply" in lines[0]
    assert "| older" in lines[1]


def test_messages_filtered_important_only_strips_month_filler_and_filters_cases_or_understandings() -> None:
    deps = SuperAgentDeps(MagicMock(), MagicMock(), uuid4(), None)
    with (
        patch("app.superagent.lookups.search_messages", return_value=[]) as mock_search,
        patch("app.superagent.lookups.rerank_hits") as mock_rerank,
    ):
        lookups.messages_filtered(
            deps,
            "what all important messages for November",
            date_from="2026-11-01",
            date_to="2026-11-30",
            important_only=True,
        )
    assert mock_search.call_args.args[2] == ""
    assert mock_search.call_args.kwargs["limit"] == lookups.DATE_BROWSE_LIMIT
    assert mock_search.call_args.kwargs["important_only"] is True
    mock_rerank.assert_not_called()

    conds = _filter_conditions(
        uuid4(),
        date_from=date(2026, 11, 1),
        date_to=date(2026, 11, 30),
        tz=AMSTERDAM,
        important_only=True,
    )
    assert len(conds) == 4
    imp_sql = str(conds[3].compile(compile_kwargs={"literal_binds": True}))
    assert "cases" in imp_sql
    assert "understandings" in imp_sql
    assert "max_urgency" not in imp_sql
    assert "brixx_ref" not in imp_sql
    assert "important_only=True" in RESEARCH_RULES
    assert "top 3 important threads" in RESEARCH_RULES
    assert "NEVER filter `c.brixx_ref IS NULL`" in QUERY_AGENT_SYSTEM_PROMPT
