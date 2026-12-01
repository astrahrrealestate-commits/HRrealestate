"""Two ways `ask_agent` answers without a model chain: a greeting costs no call at all, and a planner whose providers
all failed says so at once instead of spending minutes on further calls to the same providers."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.exceptions import FallbackExceptionGroup, ModelHTTPError

from app.api.agent.instant import PLANNER_DOWN, greeting_reply
from app.core.errors import AgentFailedError
from app.core.settings import Settings
from app.main import create_app
from tests.api_auth import as_owner
from tests.unit.api.test_super_agent_multi_task import _session

SETTINGS = Settings(database_url="postgresql+psycopg://u:p@localhost:1/db", env="dev", _env_file=None)


def _all_providers_failed() -> FallbackExceptionGroup:
    return FallbackExceptionGroup(
        "All models from FallbackModel failed",
        [ModelHTTPError(504, "gemini-3.8-flash"), ModelHTTPError(404, "gemini-old")],
    )


@contextmanager
def _client(planner_error: Exception | None = None) -> Iterator[tuple[TestClient, dict[str, MagicMock]]]:
    app = as_owner(create_app(SETTINGS, engine=MagicMock()))
    with (
        patch("app.api.agent.routes.Session", return_value=_session()),
        patch("app.api.agent.routes.run_agent", side_effect=planner_error) as planner,
        patch("app.api.agent.routes._research_answer", return_value=None) as research,
        patch("app.api.agent.routes._generate_chat_answer", return_value="chat answer") as chat,
        patch("app.api.agent.routes.owner_commands.run_command", return_value="command answer") as command,
        TestClient(app) as client,
    ):
        yield client, {"planner": planner, "research": research, "chat": chat, "command": command}


def _ask(client: TestClient, query: str) -> dict[str, Any]:
    res = client.post("/api/agent/ask", json={"query": query})
    assert res.status_code == 200
    return res.json()


@pytest.mark.parametrize("query", ["hi", "Hello!", "  hey ", "thanks", "Thank you.", "hoi"])
def test_a_greeting_has_a_reply(query: str) -> None:
    assert greeting_reply(query)


@pytest.mark.parametrize(
    "query", ["hi, what is open at Singel 412?", "help", "help me draft a reply", "ok", "", "history"]
)
def test_a_real_request_is_not_a_greeting(query: str) -> None:
    assert greeting_reply(query) is None


def test_a_greeting_calls_no_model() -> None:
    with _client() as (client, mocks):
        data = _ask(client, "hi")

    assert data["answer"] == greeting_reply("hi")
    assert data["debugInfo"]["pipeline_stage"] == "greeting"
    for mock in mocks.values():
        mock.assert_not_called()


def test_every_provider_failing_answers_at_once() -> None:
    with _client(_all_providers_failed()) as (client, mocks):
        data = _ask(client, "which tenant is waiting longest?")

    assert data["answer"] == PLANNER_DOWN
    assert data["debugInfo"]["pipeline_stage"] == "llm_error"
    for name in ("research", "chat", "command"):
        mocks[name].assert_not_called()


def test_an_exact_command_still_runs_when_the_providers_are_down() -> None:
    with _client(_all_providers_failed()) as (client, mocks):
        data = _ask(client, "tasks")

    mocks["command"].assert_called_once()
    assert data["answer"] == "command answer"


def test_a_non_transient_planner_error_keeps_the_fallback_chain() -> None:
    with _client(AgentFailedError("concierge: invalid output")) as (client, mocks):
        data = _ask(client, "which tenant is waiting longest?")

    mocks["command"].assert_called_once()
    assert data["answer"] != PLANNER_DOWN
