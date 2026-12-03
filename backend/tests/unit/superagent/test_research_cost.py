"""What one Astra lookup may cost (ADR 0025): no model call whose output nobody reads, short deadlines, light thinking,
and a rule to look in one place first."""

from typing import Any
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.core.settings import Settings
from app.llm.agents.doc_qa import DOC_QA
from app.llm.agents.owner_qa import OWNER_QA
from app.llm.calls import CallResult, model_settings
from app.superagent import lookups
from app.superagent.research_base import RESEARCH_RULES, SuperAgentDeps
from app.tools.query_agent.agent import SQLQueryProposal, propose_sql, run_query_agent


def _settings(**changes: Any) -> Settings:
    base: dict[str, Any] = {
        "database_url": "postgresql+psycopg://u:p@localhost:1/db",
        "llm_model": "google-gla:gemini-3.8-flash",
        "gemini_api_key": "k",
        "_env_file": None,
    }
    return Settings(**{**base, **changes})


def test_sql_is_proposed_by_one_recorded_agent_call_never_a_raw_http_call() -> None:
    proposal = SQLQueryProposal(sql="SELECT 1", rationale="r")
    with (
        patch("app.tools.query_agent.agent.httpx.post") as raw,
        patch("app.tools.query_agent.agent.run_agent", return_value=CallResult(proposal, uuid4())) as agent,
    ):
        got = propose_sql("how many units?", _settings(), engine=MagicMock(), company_id=uuid4())

    assert got is not None
    assert got.sql == "SELECT 1"
    agent.assert_called_once()
    raw.assert_not_called()


def test_a_query_that_only_wants_rows_writes_no_prose_with_a_model() -> None:
    executed = MagicMock(ok=True, rows=[{"tenant_name": "Piet"}], row_count=1, duration_ms=1.0)
    with (
        patch(
            "app.tools.query_agent.agent.propose_sql",
            return_value=SQLQueryProposal(sql="SELECT * FROM v_active_leases", rationale="r"),
        ),
        patch("app.tools.query_agent.agent.execute_readonly_query", return_value=executed),
        patch("app.tools.query_agent.agent.synthesize_query_answer") as prose,
    ):
        run_query_agent(MagicMock(), _settings(), uuid4(), "who rents?", summarize=False)

    prose.assert_not_called()


def test_the_research_database_lookup_asks_for_rows_only(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def query(*args: Any, **kwargs: Any) -> Any:
        seen.update(kwargs)
        return MagicMock(ok=True, display_rows=[{"a": 1}], row_count=1)

    monkeypatch.setattr(lookups, "run_query_agent", query)
    lookups.database(SuperAgentDeps(MagicMock(), _settings(), uuid4(), None), "q")

    assert seen["summarize"] is False


def test_the_research_document_lookup_skips_the_query_rewrite_call(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Settings] = []

    def retrieve(_engine: Any, settings: Settings, *_a: Any, **_k: Any) -> Any:
        seen.append(settings)
        return MagicMock(passages=[], fact=None)

    monkeypatch.setattr(lookups, "retrieve_context", retrieve)
    monkeypatch.setattr(lookups, "metadata_hits", lambda *a: [])
    monkeypatch.setattr(lookups, "Session", lambda _e: MagicMock())
    lookups.documents(SuperAgentDeps(MagicMock(), _settings(), uuid4(), None), "boiler")

    assert seen[0].rag_query_rewrite is False


def test_astra_thinks_lightly_by_default_and_can_be_raised() -> None:
    for spec in (OWNER_QA, DOC_QA):
        assert model_settings(_settings(), spec)["thinking"] == "low"
        assert model_settings(_settings(llm_astra_thinking="medium"), spec)["thinking"] == "medium"


def test_research_is_bounded_well_under_two_minutes_by_default() -> None:
    assert _settings().super_agent_deadline_sec <= 75


def test_the_research_rules_say_to_look_in_one_place_first() -> None:
    assert "START NARROW" in RESEARCH_RULES
