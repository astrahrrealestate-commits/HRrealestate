"""Unit tests for portfolio counts, ask-first options, dynamic case card labels, and exact thread navigation links."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.agent import result_cards
from app.api.agent.cards import PreviewCardData, build_cards_list
from app.api.agent.portfolio_facts import EMPTY_PORTFOLIO, PortfolioSnapshot, render_portfolio_facts
from app.context.selection import render_case_lines
from app.contracts import ConciergePlan, Intent, PlanStep
from app.core.settings import Settings
from app.llm.agents.owner_qa import CaseBrief
from app.main import create_app
from app.pipeline.concierge_base import StepResult
from tests.api_auth import as_owner
from tests.unit.api.test_super_agent_multi_task import _session

SETTINGS = Settings(database_url="postgresql+psycopg://u:p@localhost:1/db", env="dev", _env_file=None)  # type: ignore[call-arg]


def test_render_portfolio_facts_formats_category_counts_and_skips_empty() -> None:
    assert render_portfolio_facts(EMPTY_PORTFOLIO) == ""

    snap = PortfolioSnapshot(
        total_open=14,
        open_by_category={"maintenance": 6, "new_projects": 5, "finance": 3},
        total_needs_reply=9,
        needs_reply_by_category={"maintenance": 4, "new_projects": 4, "finance": 1},
        awaiting_reply_case_ids=frozenset(),
        pending_approvals=2,
        overdue_tasks=1,
        overdue_waits=3,
    )
    rendered = render_portfolio_facts(snap)
    assert "Total open cases: 14 | Needs your reply (latest message inbound): 9" in rendered
    assert "Maintenance: 6 open, 4 needing your reply" in rendered
    assert "New Projects: 5 open, 4 needing your reply" in rendered
    assert "Finance: 3 open, 1 needing your reply" in rendered
    assert "2 pending approvals, 1 overdue tasks, 3 overdue follow-ups" in rendered


def test_render_case_lines_marks_awaiting_reply_only_when_true() -> None:
    c_wait = CaseBrief(
        uuid4(), "Zakaria · Damlaan (new_projects)", "open", "high", "Summary", awaiting_reply=True, age_bucket="today"
    )
    c_other = CaseBrief(uuid4(), "Jan · Damlaan (maintenance)", "waiting_on_third_party", "normal", "Other")
    lines = render_case_lines([c_wait, c_other])
    assert "| today | awaiting_reply" in lines[0]
    assert "| awaiting_reply" not in lines[1]


def test_render_portfolio_facts_includes_timeline_split_when_populated() -> None:
    snap = PortfolioSnapshot(
        total_open=903,
        open_by_category={"maintenance": 300, "finance": 603},
        total_needs_reply=120,
        needs_reply_by_category={"maintenance": 50, "finance": 70},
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
    assert "Past 30 days (1-30d ago): 25 open cases (7 urgent), 18 approvals waiting" in rendered
    assert "Older backlog (>30d ago): 875 open cases (103 urgent), 354 approvals waiting" in rendered


def test_build_cards_list_uses_open_in_messages_for_inbox_targets() -> None:
    cid = uuid4()
    inbox_card = PreviewCardData(
        type="case_summary",
        badgeLabel="URGENT",
        unitLabel="Damlaan 18-20 (new_projects)",
        title="Case #123 · Damlaan",
        body="Awaiting signature",
        caseId=str(cid),
        targetUrl=f"/inbox?thread=case-{cid}",
    )
    maint_card = PreviewCardData(
        type="case_summary",
        badgeLabel="URGENT",
        unitLabel="42-B (maintenance)",
        title="Ticket #456 · 42-B",
        body="Leak",
        caseId=str(cid),
        targetUrl=f"/maintenance?ticket={cid}",
    )
    built = build_cards_list([inbox_card, maint_card])
    assert built[0].actions[0].label == "Open in Messages"
    assert built[0].actions[0].targetUrl == f"/inbox?thread=case-{cid}"
    assert built[1].actions[0].label == "Open in Maintenance"
    assert built[1].actions[0].targetUrl == f"/maintenance?ticket={cid}"


def test_thread_link_buttons_open_exact_inbox_or_maintenance_routes_and_skip_cards() -> None:
    c1, c2, c3 = uuid4(), uuid4(), uuid4()
    briefs = [
        CaseBrief(c1, "Anouk de Jong · 42-B (maintenance)", "open", "emergency", "Leak"),
        CaseBrief(c2, "Dani Mazri · General (new_projects)", "open", "high", "DocuSign"),
        CaseBrief(c3, "Vermeer · 42-A (finance)", "open", "high", "Invoice"),
    ]
    buttons = result_cards.thread_link_buttons(briefs, exclude_ids=frozenset({c1}))
    assert [(b.actionType, b.payload) for b in buttons] == [
        ("navigate", f"/inbox?thread=case-{c2}"),
        ("navigate", f"/inbox?thread=case-{c3}"),
    ]
    assert buttons[0].label.startswith("Thread #")
    assert "Dani Mazri" in buttons[0].label


@contextmanager
def _ask_client(
    plan: ConciergePlan, results: list[StepResult], briefs: list[CaseBrief], snap: PortfolioSnapshot
) -> Iterator[TestClient]:
    app = as_owner(create_app(SETTINGS, engine=MagicMock()))
    with (
        patch("app.api.agent.routes.Session", return_value=_session()),
        patch("app.api.agent.routes.collect_portfolio_snapshot", return_value=snap),
        patch("app.api.agent.routes.run_agent") as planner,
        patch("app.api.agent.routes.run_plan", return_value=results),
        patch(
            "app.api.agent.routes._chosen_cases",
            side_effect=lambda _e, _c, ids, *_a: [b for b in briefs if b.case_id in set(ids)],
        ),
        patch("app.api.agent.routes._research_answer", return_value=None),
        patch("app.api.agent.routes._generate_chat_answer", return_value=None),
        TestClient(app) as client,
    ):
        planner.return_value.output = plan
        yield client


def test_ask_endpoint_emits_ask_options_thread_links_and_real_total() -> None:
    c1, c2, c3 = uuid4(), uuid4(), uuid4()
    briefs = [
        CaseBrief(c1, "Anouk · 42-B (maintenance)", "open", "emergency", "Leak", awaiting_reply=True),
        CaseBrief(c2, "Dani · Damlaan (new_projects)", "open", "high", "DocuSign", awaiting_reply=True),
        CaseBrief(c3, "Vermeer · 42-A (finance)", "open", "high", "Invoice", awaiting_reply=True),
    ]
    snap = PortfolioSnapshot(
        total_open=14,
        open_by_category={"maintenance": 6, "new_projects": 5, "finance": 3},
        total_needs_reply=9,
        needs_reply_by_category={"maintenance": 4, "new_projects": 4, "finance": 1},
        awaiting_reply_case_ids=frozenset({c1, c2, c3}),
        pending_approvals=2,
        overdue_tasks=1,
        overdue_waits=0,
    )
    plan = ConciergePlan(
        in_scope=True,
        steps=[PlanStep(intent=Intent.answer, case_id=None, task_ref=None, text=None, view=None)],
        reply="You have 9 messages awaiting your reply across 14 open cases. Top issue: Anouk at 42-B.",
        show_cases=[c1],
        list_cases=[c1, c2, c3],
        ask_options=["Maintenance (4)", "New Projects (4)", "Finance (1)"],
    )
    results = [StepResult(Intent.answer, True, plan.reply or "", None, None)]
    with _ask_client(plan, results, briefs, snap) as client:
        data = client.post("/api/agent/ask", json={"query": "which messages need my reply?"}).json()

    actions: list[dict[str, Any]] = data["actions"]
    labels = [a["label"] for a in actions]
    payloads = [a["payload"] for a in actions]
    assert labels[:3] == ["Maintenance (4)", "New Projects (4)", "Finance (1)"]
    assert actions[0]["actionType"] == "query"
    assert actions[0]["isPrimary"] is True
    assert f"/inbox?thread=case-{c2}" in payloads
    assert f"/inbox?thread=case-{c3}" in payloads
    assert f"/maintenance?ticket={c1}" not in payloads  # already shown as top preview card
    assert "View all 14 cases in Maintenance" in labels
