"""Token spend (ADR 0019): Gemini bills thinking as output and thinks at the model's own default when a call says
nothing, so every call states its reasoning level and only the drafts and Astra's research use the quality tier."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.core.settings import Settings
from app.llm.agents.concierge import CONCIERGE
from app.llm.agents.doc_qa import DOC_QA
from app.llm.agents.draft_research import DRAFT_RESEARCH, ResearchSource
from app.llm.agents.owner_qa import OWNER_QA
from app.llm.agents.person_memory import PERSON_MEMORY
from app.llm.agents.proposer import PROPOSER_V14
from app.llm.agents.rag import RAG_RERANK
from app.llm.agents.understanding import UNDERSTANDING
from app.llm.calls import model_settings
from app.llm.tiers import QUALITY_AGENTS
from app.pipeline import draft_research


def _s(**kw: Any) -> Settings:
    return Settings(database_url="postgresql+psycopg://u:p@h/db", _env_file=None, **kw)  # type: ignore[call-arg]


def test_only_the_drafts_and_astra_research_are_quality_tier() -> None:
    assert frozenset({"proposer", "super_agent_research"}) == QUALITY_AGENTS


def test_an_agent_that_names_no_level_thinks_low() -> None:
    for spec in (RAG_RERANK, PERSON_MEMORY, DRAFT_RESEARCH):
        assert model_settings(_s(), spec)["thinking"] == "low"


def test_an_agent_that_names_its_level_keeps_it() -> None:
    assert model_settings(_s(), UNDERSTANDING)["thinking"] == "minimal"


def test_drafts_think_medium_by_default() -> None:
    assert model_settings(_s(), PROPOSER_V14)["thinking"] == "medium"


def test_both_levels_can_be_changed_by_environment() -> None:
    settings = _s(llm_fast_thinking="minimal", llm_quality_thinking="low")
    assert model_settings(settings, RAG_RERANK)["thinking"] == "minimal"
    assert model_settings(settings, PROPOSER_V14)["thinking"] == "low"
    assert model_settings(settings, CONCIERGE)["thinking"] == "low"


def test_astra_thinks_like_the_drafts_on_the_fast_model_and_caps() -> None:
    assert model_settings(_s(), CONCIERGE)["thinking"] == "low"
    for spec in (OWNER_QA, DOC_QA):
        chosen = model_settings(_s(), spec)
        assert (chosen["thinking"], chosen["timeout"], chosen["max_tokens"]) == ("medium", 60, 4000)


def test_draft_research_still_gets_only_the_time_that_is_left(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[float] = []

    def run(_engine: Any, settings: Settings, spec: Any, *_: Any) -> Any:
        seen.append(model_settings(settings, spec)["timeout"])
        return SimpleNamespace(output=SimpleNamespace(claims=[]))

    monkeypatch.setattr(draft_research, "run_agent", run)
    source = ResearchSource(1, "https://roz.nl/a", "ROZ", "text")
    draft_research._ask(MagicMock(), _s(llm_timeout_sec=60), uuid4(), uuid4(), ["q"], [source], 12.0)
    assert seen == [12.0]


def test_person_memory_keeps_the_long_timeout_for_its_long_input() -> None:
    chosen = model_settings(_s(llm_timeout_sec=30), PERSON_MEMORY)
    assert (chosen["timeout"], chosen["max_tokens"]) == (180, 4000)


def test_draft_research_keeps_the_time_left_even_over_the_short_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[float] = []

    def run(_engine: Any, settings: Settings, spec: Any, *_: Any) -> Any:
        seen.append(model_settings(settings, spec)["timeout"])
        return SimpleNamespace(output=SimpleNamespace(claims=[]))

    monkeypatch.setattr(draft_research, "run_agent", run)
    source = ResearchSource(1, "https://roz.nl/a", "ROZ", "text")
    draft_research._ask(MagicMock(), _s(llm_timeout_sec=30), uuid4(), uuid4(), ["q"], [source], 45.0)
    assert seen == [45.0]
