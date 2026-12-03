"""Astra's speed and time limits (ADR 0025): one turn has one time budget and at most one research run, navigation
always says something, and the stream names its turn early so a dropped connection can be recovered."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.agent import turn_budget
from app.contracts import ConciergePlan, Intent, PlanStep
from app.core.settings import Settings
from app.main import create_app
from app.pipeline.concierge import StepResult
from app.superagent.research import ResearchResult
from tests.api_auth import as_owner
from tests.unit.api.test_super_agent_multi_task import _session

SETTINGS = Settings(database_url="postgresql+psycopg://u:p@localhost:1/db", env="dev", _env_file=None)  # type: ignore[call-arg]
NO_ANSWER = StepResult(Intent.answer, False, "Sorry, I could not answer that.", None, None)


def _step(intent: Intent, view: Any = None) -> PlanStep:
    return PlanStep(intent=intent, case_id=None, task_ref=None, text=None, view=view)


@contextmanager
def _client(plan: ConciergePlan | None = None) -> Iterator[tuple[TestClient, dict[str, MagicMock]]]:
    app = as_owner(create_app(SETTINGS, engine=MagicMock()))
    with (
        patch("app.api.agent.routes.Session", return_value=_session()),
        patch("app.api.agent.routes.run_agent") as planner,
        patch("app.api.agent.routes._research_answer", return_value=None) as research,
        patch("app.api.agent.routes._generate_chat_answer", return_value="chat answer") as chat,
        TestClient(app) as client,
    ):
        planner.return_value.output = plan
        yield client, {"planner": planner, "research": research, "chat": chat}


def _ask(client: TestClient, query: str) -> dict[str, Any]:
    res = client.post("/api/agent/ask", json={"query": query})
    assert res.status_code == 200
    return res.json()


@pytest.mark.parametrize("view", ["inbox", "approvals", "calendar"])
def test_navigation_answers_with_a_sentence_and_a_button(view: str) -> None:
    plan = ConciergePlan(in_scope=True, steps=[_step(Intent.open_view, view)], reply=None)
    with _client(plan) as (client, mocks):
        data = _ask(client, f"open {view}")

    assert data["answer"].strip()
    assert any(a["actionType"] == "navigate" for a in data["actions"])
    mocks["research"].assert_not_called()
    mocks["chat"].assert_not_called()


def test_a_turn_runs_the_research_loop_at_most_once() -> None:
    """The plan's research found nothing: the empty-answer fallback must not start a second loop."""
    plan = ConciergePlan(in_scope=True, steps=[_step(Intent.answer)], reply=None, needs_research=True)
    loop = MagicMock(return_value=None)
    with (
        patch("app.api.agent.routes.make_researcher", return_value=loop),
        patch("app.pipeline.concierge_reads._owner_qa_answer", return_value=NO_ANSWER),
        _client(plan) as (client, mocks),
    ):
        data = _ask(client, "what did the notary promise about Singel 412?")

    loop.assert_called_once()
    mocks["research"].assert_not_called()
    assert data["answer"] == "chat answer"


def test_the_fallback_research_gets_only_the_time_left_in_the_turn() -> None:
    plan = ConciergePlan(in_scope=True, steps=[], reply=None)
    with (
        patch("app.api.agent.routes.owner_commands.run_command", return_value=""),
        _client(plan) as (client, mocks),
    ):
        mocks["research"].return_value = ResearchResult("found it", ())
        _ask(client, "what did the notary promise about Singel 412?")

    given: Settings = mocks["research"].call_args.args[1]
    assert 0 < given.super_agent_deadline_sec < turn_budget.DIRECT_TURN_SEC


def test_a_spent_turn_starts_no_research_and_no_further_call() -> None:
    plan = ConciergePlan(in_scope=True, steps=[], reply=None)
    with (
        patch("app.api.agent.turn_budget.DIRECT_TURN_SEC", 1.0),
        patch("app.api.agent.routes.owner_commands.run_command", return_value=""),
        _client(plan) as (client, mocks),
    ):
        data = _ask(client, "what did the notary promise about Singel 412?")

    mocks["research"].assert_not_called()
    mocks["chat"].assert_not_called()
    assert data["answer"].strip()


def test_the_budget_cuts_the_research_deadline_and_allows_one_run() -> None:
    clock = [100.0]
    budget = turn_budget.TurnBudget(60.0, clock=lambda: clock[0])
    clock[0] += 20.0

    first = budget.research_settings(SETTINGS)
    assert first is not None
    assert first.super_agent_deadline_sec == 40.0 - turn_budget.ANSWER_MARGIN_SEC
    assert budget.research_settings(SETTINGS) is None


def test_the_budget_never_raises_the_configured_deadline() -> None:
    settings = SETTINGS.model_copy(update={"super_agent_deadline_sec": 20.0})
    first = turn_budget.TurnBudget(90.0).research_settings(settings)
    assert first is not None
    assert first.super_agent_deadline_sec == 20.0


def test_a_direct_request_is_budgeted_below_a_sixty_second_proxy() -> None:
    assert turn_budget.DIRECT_TURN_SEC < 60 <= turn_budget.STREAM_TURN_SEC <= 100


def test_the_stream_names_its_conversation_and_turn_before_the_answer() -> None:
    plan = ConciergePlan(in_scope=True, steps=[_step(Intent.open_view, "inbox")], reply=None)
    with _client(plan) as (client, _mocks):
        res = client.post("/api/agent/ask/stream", json={"query": "open inbox"}, headers={"X-EstateOS-Client": "d"})

    assert res.status_code == 200
    frames = [f for f in res.text.split("\n\n") if f]
    accepted = next(json.loads(f.split("data: ", 1)[1]) for f in frames if '"accepted"' in f)
    result = json.loads(frames[-1].split("data: ", 1)[1])
    assert accepted["conversation_id"] == result["conversation_id"]
    assert accepted["turn_id"]
    assert frames.index(next(f for f in frames if '"accepted"' in f)) < len(frames) - 1
