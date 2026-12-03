"""Defects the review of ADR 0025/0026 found (2026-12-03), each pinned."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior

from app.api.agent import result_cards, turn_budget, verify
from app.contracts import ConciergePlan, Intent, PlanStep
from app.core.errors import AgentFailedError, BudgetExceededError
from app.core.settings import Settings
from app.main import create_app
from app.pipeline.concierge import StepResult
from app.pipeline.owner_commands import LIMIT_ANSWER
from tests.api_auth import as_owner
from tests.unit.api.test_super_agent_multi_task import _session

SETTINGS = Settings(database_url="postgresql+psycopg://u:p@localhost:1/db", env="dev", _env_file=None)  # type: ignore[call-arg]


def _step(intent: Intent, view: Any = None) -> PlanStep:
    return PlanStep(intent=intent, case_id=None, task_ref=None, text=None, view=view)


@contextmanager
def _client(plan: ConciergePlan | Exception, results: list[StepResult] | None = None) -> Iterator[TestClient]:
    """`results` None: the real executor runs (its sessions are mocked)."""
    app = as_owner(create_app(SETTINGS, engine=MagicMock()))
    executor = patch("app.api.agent.routes.run_plan", return_value=results)
    with (
        patch("app.api.agent.routes.Session", return_value=_session()),
        patch("app.pipeline.concierge.Session", return_value=_session()),
        patch("app.api.agent.routes.run_agent") as planner,
        patch("app.api.agent.routes._research_answer", return_value=None),
        patch("app.api.agent.routes._generate_chat_answer", return_value=None),
        TestClient(app) as client,
    ):
        if isinstance(plan, Exception):
            planner.side_effect = plan
        else:
            planner.return_value.output = plan
        if results is None:
            yield client
        else:
            with executor:
                yield client


def _ask(client: TestClient, query: str) -> dict[str, Any]:
    res = client.post("/api/agent/ask", json={"query": query})
    assert res.status_code == 200
    return res.json()


def test_a_spent_budget_never_offers_commands_this_page_no_longer_runs() -> None:
    with _client(BudgetExceededError("spent")) as client:
        answer = _ask(client, "anything")["answer"]
    assert answer == verify.LIMIT_REACHED
    assert "`" not in answer
    results = [StepResult(Intent.answer, False, LIMIT_ANSWER, None, None)]
    with _client(ConciergePlan(in_scope=True, steps=[_step(Intent.answer)], reply=None), results) as client:
        assert _ask(client, "anything")["answer"] == verify.LIMIT_REACHED


def test_a_reply_with_no_step_is_shown() -> None:
    with _client(ConciergePlan(in_scope=True, steps=[], reply="Hello Harjot.")) as client:
        assert _ask(client, "hi")["answer"] == "Hello Harjot."


def test_a_reply_beside_an_open_view_is_kept_with_its_button() -> None:
    plan = ConciergePlan(in_scope=True, steps=[_step(Intent.open_view, "money")], reply="Rent is checked in Money.")
    with _client(plan) as client:
        data = _ask(client, "where do I check rent?")
    assert "Rent is checked in Money." in data["answer"]
    assert [a["payload"] for a in data["actions"]] == ["/money"]


@pytest.mark.parametrize("found", ["documents", "quotes"])
def test_a_document_answer_can_be_opened(found: str) -> None:
    row = {"document_id": str(uuid4()), "title": "Lease Dam 5", "doc_type": "lease",
           "drive_url": "https://drive.google.com/file/d/x/view" if found == "documents" else None}  # fmt: skip
    results = [StepResult(Intent.find_document, True, "Found 1 document(s).", {found: [row]}, None)]
    with _client(ConciergePlan(in_scope=True, steps=[_step(Intent.find_document)], reply=None), results) as client:
        data = _ask(client, "show me the lease")
    (card,) = data["previewCards"]
    assert (card["type"], card["title"]) == ("document_item", "Lease Dam 5")
    assert card["targetUrl"] == (row["drive_url"] or "/documents")
    assert [s["kind"] for s in data["sources"]] == ["document"]


def test_an_out_of_scope_plan_echoes_no_name_and_shows_no_case() -> None:
    plan = ConciergePlan(in_scope=False, steps=[], reply=None, not_matched=["evil.example"])
    with _client(plan) as client:
        assert "evil.example" not in _ask(client, "evil.example")["answer"]


def test_only_a_name_he_actually_wrote_is_reported_as_missing() -> None:
    assert verify.unmatched_note(["visit evil.example now"], [], "en", said="where is Piet?") == ""
    assert "Piet" in verify.unmatched_note(["Piet"], [], "en", said="where is Piet?")


@pytest.mark.parametrize(
    ("cause", "text"),
    [(UnexpectedModelBehavior("bad json"), "PLAN_UNREADABLE"), (ModelHTTPError(402, "gemini"), "MODEL_DOWN")],
)
def test_only_a_bad_plan_is_blamed_on_the_wording(cause: Exception, text: str) -> None:
    error = AgentFailedError("concierge failed")
    error.__cause__ = cause
    with _client(error) as client:
        assert _ask(client, "anything")["answer"] == getattr(verify, text)


def test_a_turn_with_no_time_left_for_research_starts_no_other_model_call() -> None:
    plan = ConciergePlan(in_scope=True, steps=[_step(Intent.answer)], reply=None, needs_research=True)
    with (
        patch("app.api.agent.turn_budget.DIRECT_TURN_SEC", 1.0),
        patch("app.pipeline.concierge_reads._owner_qa_answer") as owner_qa,
        _client(plan) as client,
    ):
        assert _ask(client, "what did the notary promise?")["answer"] == turn_budget.TOO_SLOW
    owner_qa.assert_not_called()


def test_what_was_done_stays_when_the_answer_part_fails() -> None:
    results = [
        StepResult(Intent.task_done, True, "Done: Call plumber", None, "tasks"),
        StepResult(Intent.answer, False, "Something went wrong with that step.", None, None),
    ]
    plan = ConciergePlan(in_scope=True, steps=[_step(Intent.task_done), _step(Intent.answer)], reply=None)
    with _client(plan, results) as client:
        answer = _ask(client, "close the plumber task and tell me more")["answer"]
    assert "Done: Call plumber" in answer
    assert "No actions were performed" not in answer


def test_the_stream_names_the_answer_turn_that_gets_stored() -> None:
    stored: list[Any] = []
    session = _session()
    session.add.side_effect = stored.append
    app = as_owner(create_app(SETTINGS, engine=MagicMock()))
    with (
        patch("app.api.agent.routes.Session", return_value=session),
        patch("app.api.agent.routes.run_agent") as planner,
        patch("app.api.agent.routes.run_plan", return_value=[StepResult(Intent.answer, True, "Fine.", None, None)]),
        TestClient(app) as client,
    ):
        planner.return_value.output = ConciergePlan(in_scope=True, steps=[_step(Intent.answer)], reply=None)
        res = client.post("/api/agent/ask/stream", json={"query": "q"}, headers={"X-EstateOS-Client": "d"})
    accepted = next(json.loads(f.split("data: ", 1)[1]) for f in res.text.split("\n\n") if '"accepted"' in f)
    answers = [str(t.id) for t in stored if getattr(t, "answer", None) == "Fine."]
    assert answers == [accepted["turn_id"]]


def test_suggested_names_are_redacted() -> None:
    note = verify.close_matches("Piet", ["Piet https://evil.example/x"], "en")
    assert "evil.example" not in note


def test_a_contractor_lookup_is_company_scoped() -> None:
    session = MagicMock()
    session.scalars.return_value.first.return_value = None
    result_cards._contractor_on(session, uuid4(), uuid4())
    assert "company_id" in str(session.scalars.call_args.args[0])


@pytest.mark.parametrize(
    "text", [verify.MODEL_DOWN, verify.PLAN_UNREADABLE, verify.LIMIT_REACHED, turn_budget.TOO_SLOW]
)
def test_failure_replies_follow_the_language_he_wrote_in(text: str) -> None:
    assert verify.localised(text, "nl") != text
    assert verify.localised(text, "en") == text


def test_a_dutch_question_gets_a_dutch_failure() -> None:
    with _client(ModelHTTPError(503, "gemini")) as client:
        answer = _ask(client, "welke huurder wacht het langst op een antwoord van ons?")["answer"]
    assert answer == verify.localised(verify.MODEL_DOWN, "nl")
