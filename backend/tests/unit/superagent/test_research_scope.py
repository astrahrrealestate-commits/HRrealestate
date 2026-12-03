"""The research loop starts where the plan says (spec 2026-12-03): only those lookups at first, every one after a first
lookup has come back, and a light question gets few lookups and little time."""

from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.contracts import LookIn
from app.core.settings import Settings
from app.pipeline.concierge_base import ResearchScope
from app.superagent import research
from app.superagent.research_base import LOOKUP_CALLS, LOOKUP_DEADLINE_SEC, NO_MORE_LOOKUPS

SEARCHES = {
    "query_database", "search_communications", "search_cases", "search_web", "check_calendar", "check_free_busy",
    "search_documents",
}  # fmt: skip
OPENERS = {"open_message", "open_thread", "open_document", "open_person", "open_case"}


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(research, "check_budget", lambda *a, **k: None)
    monkeypatch.setattr(research, "record_call", lambda *a: None)
    monkeypatch.setattr(research, "named_people", lambda *a: ())
    monkeypatch.setattr(research, "with_links", lambda _e, _c, sources: tuple(sources))
    for name in ("_messages", "_documents", "_database"):
        monkeypatch.setattr(research, name, lambda deps, arg: ("something", 1))


def _run(
    monkeypatch: pytest.MonkeyPatch, scope: ResearchScope | None, calls: list[tuple[str, dict[str, Any]]]
) -> tuple[list[set[str]], list[str]]:
    """Runs the loop with a scripted model; returns the tools offered on each request and the last tool returns."""
    offered: list[set[str]] = []
    returns: list[str] = []

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        offered.append({t.name for t in info.function_tools})
        got = [str(p.content) for m in messages for p in getattr(m, "parts", []) if isinstance(p, ToolReturnPart)]
        returns[:] = got
        if len(got) < len(calls):
            return ModelResponse(parts=[ToolCallPart(*calls[len(got)])])
        return ModelResponse(
            parts=[ToolCallPart(info.output_tools[0].name, {"answer": "done", "sources": [], "found": False})]
        )

    monkeypatch.setattr(research, "build_model", lambda _s, _n: FunctionModel(model))
    settings = Settings(
        database_url="postgresql+psycopg://u:p@localhost:1/db", llm_model="google-gla:x", _env_file=None
    )  # type: ignore[call-arg]
    kwargs: dict[str, Any] = {} if scope is None else {"scope": scope}
    research.run_research(MagicMock(), settings, uuid4(), "SYSTEM", [], "q", embedder=None, **kwargs)
    return offered, returns


def test_only_the_chosen_places_are_offered_until_one_has_answered(monkeypatch: pytest.MonkeyPatch) -> None:
    offered, _ = _run(monkeypatch, ResearchScope((LookIn.mail,)), [("search_communications", {"query": "boiler"})])

    assert offered[0] & SEARCHES == {"search_communications"}
    assert offered[0] >= OPENERS
    assert offered[1] >= SEARCHES  # a wrong first choice costs one lookup, never the answer


def test_the_calendar_choice_offers_both_calendar_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    offered, _ = _run(monkeypatch, ResearchScope((LookIn.calendar,)), [])
    assert offered[0] & SEARCHES == {"check_calendar", "check_free_busy"}


def test_no_choice_offers_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    offered, _ = _run(monkeypatch, None, [])
    assert offered[0] >= SEARCHES


def test_a_light_question_gets_few_lookups(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = [("search_communications", {"query": str(i)}) for i in range(LOOKUP_CALLS + 1)]
    _, returns = _run(monkeypatch, ResearchScope((LookIn.mail,), deep=False), calls)
    assert returns[-1] == NO_MORE_LOOKUPS
    assert NO_MORE_LOOKUPS not in returns[:LOOKUP_CALLS]


def test_a_light_question_gets_little_time(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[float] = []

    def start(deadline: float, *_: Any) -> Any:
        seen.append(deadline)
        raise RuntimeError("stop here")

    monkeypatch.setattr(research, "_start", start)
    _run(monkeypatch, ResearchScope(deep=False), [])
    assert seen == [LOOKUP_DEADLINE_SEC]
