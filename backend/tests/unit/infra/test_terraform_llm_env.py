"""The LLM variables the task definitions set must load into `Settings` and pass prod's Gemini-only start-up check.

A typo here would only show at deploy time (the API refuses to boot), so the values are read from the terraform files
and run through the same code the container runs.
"""

import re
from pathlib import Path

import pytest

from app.core.settings import Settings
from app.core.startup import production_problems

ROOT = Path(__file__).resolve().parents[4]
ENVIRONMENTS = ("prod", "stage")


def _variables(environment: str) -> dict[str, str]:
    text = (ROOT / "terraform" / "environments" / environment / "main.tf").read_text()
    return dict(re.findall(r'\{ name = "((?:LLM|CONCIERGE)_[A-Z_]+)", value = "([^"]*)" \}', text))


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_the_fallbacks_are_gemini_models_thinking_low_with_a_30_second_first_token_deadline(environment: str) -> None:
    variables = _variables(environment)
    assert variables["LLM_FALLBACK_MODELS"] == "google-gla:gemini-3.5-flash,google-gla:gemini-3.5-flash-lite"
    assert variables["LLM_FALLBACK_THINKING"] == "low"
    assert variables["LLM_FIRST_TOKEN_TIMEOUT_SEC"] == "30"
    assert variables["LLM_MODEL"] == "google-gla:gemini-3.8-flash"


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_the_values_load_into_settings_and_pass_the_prod_model_check(environment: str) -> None:
    variables = _variables(environment)
    settings = Settings(  # type: ignore[call-arg]
        database_url="postgresql+psycopg://u:p@h/db",
        env="prod",
        llm_model=variables["LLM_MODEL"],
        embedding_model="google-gla:gemini-embedding-001",
        llm_fallback_models=variables["LLM_FALLBACK_MODELS"],
        llm_fallback_thinking=variables["LLM_FALLBACK_THINKING"],
        llm_first_token_timeout_sec=float(variables["LLM_FIRST_TOKEN_TIMEOUT_SEC"]),
        gemini_api_key="g-test",
        _env_file=None,
    )
    assert settings.llm_fallback_models == ["google-gla:gemini-3.5-flash", "google-gla:gemini-3.5-flash-lite"]
    assert [p for p in production_problems(settings) if "llm" in p or "model" in p] == []


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_the_planner_runs_on_the_steady_fast_model_and_passes_the_prod_model_check(environment: str) -> None:
    variables = _variables(environment)
    assert variables["CONCIERGE_MODEL"] == "google-gla:gemini-3.5-flash"
    settings = Settings(  # type: ignore[call-arg]
        database_url="postgresql+psycopg://u:p@h/db",
        env="prod",
        llm_model=variables["LLM_MODEL"],
        concierge_model=variables["CONCIERGE_MODEL"],
        embedding_model="google-gla:gemini-embedding-001",
        gemini_api_key="g-test",
        _env_file=None,
    )
    assert [p for p in production_problems(settings) if "concierge" in p or "model" in p] == []
