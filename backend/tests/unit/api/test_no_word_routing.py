"""What Astra does and shows comes from the plan's choices and verified rows, never from words in the owner's question
(spec 2026-12-03)."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior

from app.api.agent import result_cards, verify
from app.api.agent.cards import ActionButtonData, PreviewCardData
from app.contracts import ConciergePlan, Intent, PlanStep
from app.core.errors import AgentFailedError
from app.core.settings import Settings
from app.llm.agents.owner_qa import CaseBrief
from app.main import create_app
from app.pipeline.concierge import StepResult
from app.pipeline.concierge_base import NEED_DETAIL, NOT_FOUND, NOT_SHOWN
from app.pipeline.owner_commands import LIMIT_ANSWER
from tests.api_auth import as_owner
from tests.unit.api.test_super_agent_multi_task import _session

SETTINGS = Settings(database_url="postgresql+psycopg://u:p@localhost:1/db", env="dev", _env_file=None)  # type: ignore[call-arg]
ANSWER = "Sorry for the wait: which lease do you mean? The bill is in the PDF."


def _bad_plan() -> AgentFailedError:
    error = AgentFailedError("concierge: bad output")
    error.__cause__ = UnexpectedModelBehavior("bad json")
    return error


def _plan(*intents: Intent, view: Any = None, **chosen: Any) -> ConciergePlan:
    steps = [PlanStep(intent=i, case_id=None, task_ref=None, text=None, view=view) for i in intents]
    return ConciergePlan(in_scope=True, steps=steps, reply=None, **chosen)


@contextmanager
def _client(plan: ConciergePlan | Exception, results: list[StepResult]) -> Iterator[tuple[TestClient, MagicMock]]:
    app = as_owner(create_app(SETTINGS, engine=MagicMock()))
    with (
        patch("app.api.agent.routes.Session", return_value=_session()),
        patch("app.api.agent.routes.run_agent") as planner,
        patch("app.api.agent.routes.run_plan", return_value=results) as executor,
        patch("app.api.agent.routes._research_answer", return_value=None),
        patch("app.api.agent.routes._generate_chat_answer", return_value=None),
        TestClient(app) as client,
    ):
        if isinstance(plan, Exception):
            planner.side_effect = plan
        else:
            planner.return_value.output = plan
        yield client, executor


def _ask(client: TestClient, query: str) -> dict[str, Any]:
    res = client.post("/api/agent/ask", json={"query": query})
    assert res.status_code == 200
    return res.json()


@pytest.mark.parametrize(
    "query",
    [
        "what should I do first about the repair ticket?",
        "did Billy send the bill or a quote?",
        "what does the pdf clause say about the Dorpsstraat 9 file?",
        "hi",
        "done #abc123",
        "draft replies for all open tickets",
    ],
)
def test_any_wording_gets_exactly_the_planned_answer_and_no_extra_cards(query: str) -> None:
    results = [StepResult(Intent.answer, True, ANSWER, None, None)]
    with _client(_plan(Intent.answer), results) as (client, executor):
        data = _ask(client, query)

    assert data["answer"] == ANSWER
    assert (data["cards"], data["previewCard"], data["actions"]) == ([], None, [])
    assert [s.intent for s in executor.call_args.args[3].steps] == [Intent.answer]


@pytest.mark.parametrize("view", ["inbox", "approvals", "waiting", "tenants", "knowledge", "tasks", "reports"])
def test_opening_any_view_says_so_in_a_sentence_with_its_button(view: str) -> None:
    results = [StepResult(Intent.open_view, True, f"Opening {view}.", None, view)]
    with _client(_plan(Intent.open_view, view=view), results) as (client, _):
        data = _ask(client, f"open {view}")

    (button,) = data["actions"]
    assert data["answer"] == f"Use the button below: {button['label']}."


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (_bad_plan(), verify.PLAN_UNREADABLE),
        (ModelHTTPError(503, "gemini"), verify.MODEL_DOWN),
    ],
)
def test_a_planner_failure_is_said_plainly_and_nothing_runs(error: Exception, text: str) -> None:
    with _client(error, []) as (client, executor):
        data = _ask(client, "done #abc123")

    assert data["answer"] == text
    assert data["cards"] == []
    executor.assert_not_called()


def test_a_named_thing_that_is_not_on_file_is_said_with_close_matches() -> None:
    note = verify.unmatched_note(["Dorpstraat 9", "Piet"], ["Dorpsstraat 9", "Piet Jansen"], "en")
    assert "Dorpstraat 9" in note
    assert "Dorpsstraat 9" in note.split("Did you mean")[1]
    assert "Piet”" not in note  # a name the records hold is not reported


def test_only_cases_the_planner_was_shown_get_a_card() -> None:
    known = CaseBrief(uuid4(), "Sanne · Dorpsstraat 9 (maintenance)", "open", "high", "Leak")
    found = result_cards.shown_cases([UUID(int=999), known.case_id], [known])
    assert found == [known]


@pytest.mark.parametrize(
    ("columns", "badge"),
    [
        (["Property", "Net Profit (€)"], "PROFITABILITY"),
        (["Tenant", "Lease Start"], "LEASES"),
        (["Ticket", "Urgency"], "TICKETS"),
        (["Property", "Unit"], "PROPERTIES"),
        (["Something"], "PORTFOLIO DATA"),
    ],
)
def test_a_data_table_is_labelled_by_its_columns(columns: list[str], badge: str) -> None:
    rows = [dict.fromkeys(columns, "x"), dict.fromkeys(columns, "y")]
    card, _ = result_cards.query_card(rows, columns, 2)
    assert card is not None
    assert card.badgeLabel == badge


def test_the_ask_route_matches_nothing_in_the_owners_words() -> None:
    """A guard: a new keyword shortcut in the route fails here, with this reason."""
    source = Path(__file__).resolve().parents[3] / "app" / "api" / "agent"
    text = "\n".join(p.read_text() for p in source.glob("*.py"))
    for pattern in ("q_low", "req.query.lower()", "in req.query", "re.search(pattern, req.query", "query.lower()"):
        assert pattern not in text, f"{pattern}: the planner's choices decide, not the owner's words (spec 2026-12-03)"


@pytest.mark.parametrize(
    ("asked", "drafted", "said"),
    [
        ("whatsapp", "gmail", "this draft is an email"),
        ("gmail", "whatsapp", "this draft is a WhatsApp message"),
        ("gmail", "gmail", ""),
        (None, "whatsapp", ""),
    ],
)
def test_another_channel_than_the_planned_one_is_said(asked: str | None, drafted: str, said: str) -> None:
    note = result_cards.channel_note(asked, drafted, "x")
    assert said in note
    assert bool(note) is bool(said)


def test_a_house_number_is_matched_whole_never_as_the_start_of_another() -> None:
    note = verify.unmatched_note(["Prinsengracht 1"], ["Prinsengracht 10"], "en")
    assert "\u201cPrinsengracht 1\u201d" in note


def test_a_spent_budget_is_said_as_such_not_replaced() -> None:
    results = [StepResult(Intent.answer, False, LIMIT_ANSWER, None, None)]
    with _client(_plan(Intent.answer), results) as (client, _):
        data = _ask(client, "which tenant waits longest?")

    assert data["answer"] == verify.LIMIT_REACHED


@pytest.mark.parametrize("reason", [NOT_FOUND, NOT_SHOWN, NEED_DETAIL])
def test_a_case_that_cannot_be_verified_asks_which_one_with_real_matches(reason: str) -> None:
    match = CaseBrief(uuid4(), "Sanne \u00b7 Dorpsstraat 9 (maintenance)", "open", "high", "Leak")
    results = [StepResult(Intent.draft_reply, False, reason, None, None)]
    with (
        patch("app.api.agent.routes._candidates", return_value=[match.label]),
        _client(_plan(Intent.draft_reply), results) as (client, _),
    ):
        data = _ask(client, "reply to her")

    assert "Which one do you mean?" in data["answer"]
    assert match.label in data["answer"]


def test_only_the_cases_matched_to_his_words_are_offered() -> None:
    wanted = CaseBrief(uuid4(), "Sanne", "open", "high", "Leak")
    other = CaseBrief(uuid4(), "Piet", "open", "normal", "Rent")
    assert verify.candidates([wanted.case_id], [other, wanted]) == ["Sanne"]
    assert verify.candidates([], [other, wanted]) == []
    assert verify.which_one([], "en") == ""


def _quote_card() -> PreviewCardData:
    return PreviewCardData(type="financial_item", badgeLabel="QUOTE", unitLabel="", title="Bakker", targetUrl="/money")


@pytest.mark.parametrize(
    ("shown", "in_scope", "expect_cards"),
    [(True, True, True), (False, True, False), (True, False, False)],
)
def test_quote_cards_appear_only_when_the_plan_chose_them_and_is_in_scope(
    shown: bool, in_scope: bool, expect_cards: bool
) -> None:
    """Words like "quote" or "bill" in the question change nothing: only the plan's `show_quotes` does."""
    plan = ConciergePlan(
        in_scope=in_scope, steps=[_step_of(Intent.answer)] if in_scope else [], reply=None, show_quotes=shown
    )
    results = [StepResult(Intent.answer, True, "Here they are.", None, None)]
    buttons = [ActionButtonData(label="Open in Money", actionType="navigate", payload="/money", isPrimary=True)]
    with (
        patch("app.api.agent.routes.result_cards.quote_cards", return_value=([_quote_card()], buttons)) as builder,
        _client(plan, results) as (client, _),
    ):
        data = _ask(client, "show me the latest quotes and the bill")
    assert bool(data["previewCards"]) is expect_cards
    assert builder.called is expect_cards
    if expect_cards:
        assert [a["payload"] for a in data["actions"]] == ["/money"]


def _step_of(intent: Intent) -> PlanStep:
    return PlanStep(intent=intent, case_id=None, task_ref=None, text=None, view=None)
