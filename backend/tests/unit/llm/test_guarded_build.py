"""`build_model` puts the guard on every real model: a first-token deadline everywhere a person is not waiting on a long
document, and a reasoning cap on fallbacks only. The primary keeps the level its tier asks for."""

from typing import Any

import pytest
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.google import GoogleModel

from app.core.settings import Settings
from app.llm.calls import AgentSpec, model_settings
from app.llm.guarded_model import GuardedModel
from app.llm.runtime import build_model
from app.llm.tiers import INTERACTIVE_AGENTS, INTERACTIVE_TIMEOUT_SEC, SLOW_AGENTS


def _s(**kw: object) -> Settings:
    base: dict[str, Any] = {
        "llm_model": "google-gla:gemini-3.8-flash",
        "gemini_api_key": "g-test",
        "llm_fallback_models": "google-gla:gemini-3.5-flash,google-gla:gemini-3.5-flash-lite",
    }
    return Settings(database_url="postgresql+psycopg://u:p@h/db", _env_file=None, **{**base, **kw})  # type: ignore[arg-type]


def test_the_defaults_are_a_low_fallback_level_and_a_30_second_first_token_deadline() -> None:
    settings = _s()
    assert (settings.llm_fallback_thinking, settings.llm_first_token_timeout_sec) == ("low", 30.0)


def test_the_reasoning_cap_must_be_a_known_level() -> None:
    with pytest.raises(ValueError, match="llm_fallback_thinking"):
        _s(llm_fallback_thinking="extreme")


def test_the_chain_is_the_guarded_primary_then_the_guarded_fallbacks_in_order() -> None:
    chain = build_model(_s(), "proposer")
    assert isinstance(chain, FallbackModel)
    assert [type(m) for m in chain.models] == [GuardedModel] * 3
    assert [m.model_name for m in chain.models] == ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"]
    assert all(isinstance(m.wrapped, GoogleModel) for m in chain.models if isinstance(m, GuardedModel))


def test_only_the_fallbacks_are_capped_the_primary_keeps_its_tiers_level() -> None:
    chain = build_model(_s(), "proposer")
    assert isinstance(chain, FallbackModel)
    caps = [m.thinking_cap for m in chain.models if isinstance(m, GuardedModel)]
    assert caps == [None, "low", "low"]


def test_the_fallback_cap_follows_the_setting() -> None:
    chain = build_model(_s(llm_fallback_thinking="minimal"), "proposer")
    assert isinstance(chain, FallbackModel)
    assert [m.thinking_cap for m in chain.models if isinstance(m, GuardedModel)] == [None, "minimal", "minimal"]


def test_every_model_in_the_chain_gets_the_first_token_deadline() -> None:
    chain = build_model(_s(llm_first_token_timeout_sec=12), "concierge")
    assert isinstance(chain, FallbackModel)
    assert {m.first_token_timeout for m in chain.models if isinstance(m, GuardedModel)} == {12.0}


@pytest.mark.parametrize("agent", sorted(SLOW_AGENTS))
def test_long_document_agents_have_no_first_token_deadline(agent: str) -> None:
    """A scanned or long document legitimately takes longer than 30 s before its first token (tiers.SLOW_AGENTS)."""
    chain = build_model(_s(), agent)
    assert isinstance(chain, FallbackModel)
    assert {m.first_token_timeout for m in chain.models if isinstance(m, GuardedModel)} == {None}


def test_a_zero_deadline_switches_the_watchdog_off_but_keeps_the_cap() -> None:
    chain = build_model(_s(llm_first_token_timeout_sec=0), "proposer")
    assert isinstance(chain, FallbackModel)
    guarded = [m for m in chain.models if isinstance(m, GuardedModel)]
    assert [m.first_token_timeout for m in guarded] == [None, None, None]
    assert [m.thinking_cap for m in guarded] == [None, "low", "low"]


def test_a_single_model_is_still_guarded_without_a_cap() -> None:
    model = build_model(_s(llm_fallback_models=""), "owner_qa")
    assert isinstance(model, GuardedModel)
    assert (model.first_token_timeout, model.thinking_cap) == (30.0, None)


def test_the_fake_model_is_never_wrapped() -> None:
    assert not isinstance(
        build_model(Settings(database_url="postgresql+psycopg://u:p@h/db", _env_file=None), "understanding"),
        (GuardedModel, FallbackModel),
    )  # type: ignore[call-arg]


def test_a_fallback_without_its_key_is_still_left_out() -> None:
    model = build_model(_s(llm_fallback_models="openai:gpt-4.1-mini", openai_api_key=None), "proposer")
    assert isinstance(model, GuardedModel)


def test_a_fallback_equal_to_the_primary_is_left_out() -> None:
    chain = build_model(_s(llm_fallback_models="google-gla:gemini-3.8-flash,google-gla:gemini-3.5-flash"), "proposer")
    assert isinstance(chain, FallbackModel)
    assert [m.model_name for m in chain.models] == ["gemini-3.8-flash", "gemini-3.5-flash"]


# ---- the primary's reasoning level and the total timeout are untouched (tiers.py, calls.model_settings) -------------


@pytest.mark.parametrize(
    ("agent", "level"),
    [("proposer", "medium"), ("super_agent_research", "medium"), ("concierge", "low"), ("owner_qa", "low")],
)
def test_the_primary_keeps_the_level_of_its_tier(agent: str, level: str) -> None:
    """The quality tier thinks `medium`; Astra's own reads think `low` (ADR 0025). The research loop sets its level
    itself (`research_run`)."""
    spec: AgentSpec[Any] = AgentSpec(name=agent, prompt=None, output_type=object, finalize=lambda o, _p: o)  # type: ignore[arg-type]
    assert model_settings(_s(), spec).get("thinking") == level


def test_the_total_timeouts_are_unchanged() -> None:
    interactive: AgentSpec[Any] = AgentSpec(name="concierge", prompt=None, output_type=object, finalize=lambda o, _p: o)  # type: ignore[arg-type]
    assert INTERACTIVE_TIMEOUT_SEC == 60.0
    assert "concierge" in INTERACTIVE_AGENTS
    assert model_settings(_s(llm_timeout_sec=30), interactive).get("timeout") == 60.0


# ---- end to end through run_agent -----------------------------------------------------------------------------------


def test_a_stalled_primary_fails_over_inside_run_agent_and_the_row_keeps_the_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The call that stage lost a minute on: the primary never answers, the fallback does; the agent run returns the
    fallback's answer in about the first-token deadline, and the audit row is written once."""
    import asyncio
    import time
    from unittest.mock import MagicMock
    from uuid import uuid4

    from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

    from app.contracts import Category, Channel, Entities, Suspicious, Understanding, Urgency
    from app.llm import calls
    from app.llm.agents.understanding import UNDERSTANDING, understanding_prompt

    async def stalled(messages: Any, info: AgentInfo) -> Any:
        await asyncio.sleep(30)
        yield "never"

    async def healthy(messages: Any, info: AgentInfo) -> Any:
        tool = info.output_tools[0].name
        args = Understanding(
            category=Category.maintenance, intent="Lekkage", urgency=Urgency.normal, requires_reply=True,
            entities=Entities.none(), suspicious=Suspicious(flag=False, reason=None), confidence=0.9,
            sender_role=None, needs_research=False, research_questions=[], prompt_version="understanding/v4",
        ).model_dump_json()  # fmt: skip
        yield {0: DeltaToolCall(name=tool, json_args=args)}

    def never(messages: Any, info: AgentInfo) -> Any:
        raise AssertionError("the plain path must not be used while a deadline is set")

    chain = FallbackModel(
        GuardedModel(FunctionModel(never, stream_function=stalled, model_name="primary"), first_token_timeout=0.3),
        GuardedModel(
            FunctionModel(never, stream_function=healthy, model_name="rescue"),
            first_token_timeout=0.3,
            thinking_cap="low",
        ),
    )
    rows: list[Any] = []
    monkeypatch.setattr(calls, "build_model", lambda settings, name: chain)
    monkeypatch.setattr(calls, "_record", lambda _engine, row: rows.append(row))
    monkeypatch.setattr(calls, "check_budget", lambda *a, **k: None)
    started = time.perf_counter()
    result = calls.run_agent(
        MagicMock(),
        _s(),
        UNDERSTANDING,
        understanding_prompt(text="Lekkage in badkamer", channel=Channel.whatsapp),
        calls.CallContext(company_id=uuid4(), purpose="triage"),
    )
    assert time.perf_counter() - started < 3
    assert result.output.intent == "Lekkage"
    assert len(rows) == 1
    assert rows[0].error is None
