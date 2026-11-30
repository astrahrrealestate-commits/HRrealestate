from typing import Any

import pytest

from app.core.settings import Settings
from app.llm.agents.case_summary import CASE_SUMMARY
from app.llm.agents.concierge import CONCIERGE
from app.llm.agents.doc_classifier import DOC_CLASSIFIER
from app.llm.agents.doc_reader import DOC_OCR, DOC_READER
from app.llm.agents.proposer import PROPOSER, PROPOSER_DOCS, PROPOSER_GUIDED, PROPOSER_PERSONA
from app.llm.agents.quote_reader import QUOTE_READER
from app.llm.agents.understanding import UNDERSTANDING
from app.llm.calls import AgentSpec, model_settings


def _settings() -> Settings:
    return Settings(database_url="postgresql+psycopg://u:p@h/db", _env_file=None)  # type: ignore[call-arg]


def test_inbox_critical_path_agents_do_not_spend_hidden_thinking_tokens() -> None:
    assert model_settings(_settings(), CASE_SUMMARY)["thinking"] is False
    assert model_settings(_settings(), UNDERSTANDING)["thinking"] == "minimal"


def test_drafts_are_quality_tier_and_think_medium() -> None:
    """M13: the drafts Harjot sends are worth the reasoning (app.llm.tiers); see tests/unit/llm/test_tiers.py."""
    for proposer in (PROPOSER, PROPOSER_DOCS, PROPOSER_GUIDED, PROPOSER_PERSONA):
        assert model_settings(_settings(), proposer)["thinking"] == "medium"


def test_the_planner_thinks_medium_with_the_global_caps() -> None:
    chosen = model_settings(_settings(), CONCIERGE)
    assert chosen["thinking"] == "medium"
    assert chosen["max_tokens"] == _settings().llm_max_output_tokens
    assert chosen["timeout"] == _settings().llm_timeout_sec


@pytest.mark.parametrize("spec", [DOC_READER, DOC_OCR, DOC_CLASSIFIER, QUOTE_READER], ids=lambda s: s.name)
def test_agents_that_read_whole_documents_get_the_long_timeout(spec: AgentSpec[Any]) -> None:
    """A deployment sets the short timeout to 30 s: reading a scanned PDF takes longer and came back as a 504."""
    settings = _settings().model_copy(update={"llm_timeout_sec": 30.0})
    assert model_settings(settings, spec)["timeout"] == settings.llm_quality_timeout_sec
