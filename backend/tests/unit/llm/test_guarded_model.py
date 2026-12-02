"""A stalled model call fails over in 30 s, not 60, and a fallback never thinks harder than `low` (QA 2026-12-02).

Stage hit `ModelHTTPError 504 gemini-3.8-flash: Deadline expired` after ~59 s: a stalled call waited out the whole
timeout. The model now streams internally: no first token within the deadline is a 504 that `FallbackModel` fails over
on, while a call that has started answering is never cut. A fallback also runs at a capped reasoning level.
"""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.exceptions import FallbackExceptionGroup, ModelHTTPError
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings

from app.llm.calls import is_transient
from app.llm.guarded_model import GuardedModel


class Answer(BaseModel):
    text: str


class _Spy(WrapperModel):
    """Records what the guard hands to the model it wraps (a FunctionModel reports settings after its own changes)."""

    def __init__(self, wrapped: Model, seen: list[ModelSettings | None]):
        super().__init__(wrapped)
        self.seen = seen

    async def request(self, messages: Any, model_settings: Any, model_request_parameters: Any) -> Any:
        self.seen.append(model_settings)
        return await super().request(messages, model_settings, model_request_parameters)

    @asynccontextmanager
    async def request_stream(
        self, messages: Any, model_settings: Any, model_request_parameters: Any, run_context: Any = None
    ) -> AsyncIterator[Any]:
        self.seen.append(model_settings)
        async with super().request_stream(messages, model_settings, model_request_parameters, run_context) as stream:
            yield stream


def _answer(text: str = "ok") -> dict[int, DeltaToolCall]:
    return {0: DeltaToolCall(name="final_result", json_args=f'{{"text": "{text}"}}')}


def _model(*, first_delay: float = 0.0, gap: float = 0.0) -> FunctionModel:
    """A model that waits `first_delay` before its first chunk and `gap` between the next ones; records the settings."""

    async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[Any]:
        await asyncio.sleep(first_delay)
        yield "partial "
        await asyncio.sleep(gap)
        yield _answer("done")

    def plain(messages: list[ModelMessage], info: AgentInfo) -> Any:
        from pydantic_ai.messages import ModelResponse, ToolCallPart

        return ModelResponse(parts=[ToolCallPart("final_result", {"text": "plain"})])

    return FunctionModel(plain, stream_function=stream)


def _run(model: Any, settings: ModelSettings | None = None) -> Any:
    return Agent(model, output_type=Answer).run_sync("hi", model_settings=settings)


# ---- reasoning level of a fallback ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("asked", "got"),
    [("medium", "low"), ("high", "low"), ("xhigh", "low"), ("low", "low"), ("minimal", "minimal"), (None, "low")],
)
def test_a_fallback_never_thinks_above_its_cap(asked: Any, got: str) -> None:
    seen: list[ModelSettings | None] = []
    _run(GuardedModel(_Spy(_model(), seen), thinking_cap="low"), ModelSettings(thinking=asked) if asked else None)
    assert (seen[0] or {}).get("thinking") == got


def test_thinking_switched_off_stays_off() -> None:
    seen: list[ModelSettings | None] = []
    _run(GuardedModel(_Spy(_model(), seen), thinking_cap="low"), ModelSettings(thinking=False))
    assert (seen[0] or {}).get("thinking") is False


def test_a_model_without_a_cap_keeps_the_callers_level() -> None:
    seen: list[ModelSettings | None] = []
    _run(GuardedModel(_Spy(_model(), seen), thinking_cap=None), ModelSettings(thinking="medium"))
    assert (seen[0] or {}).get("thinking") == "medium"


def test_the_other_settings_pass_through_untouched() -> None:
    seen: list[ModelSettings | None] = []
    _run(
        GuardedModel(_Spy(_model(), seen), thinking_cap="low"),
        ModelSettings(thinking="high", max_tokens=123, timeout=45),
    )
    assert (seen[0] or {}) | {"thinking": "low"} == {"thinking": "low", "max_tokens": 123, "timeout": 45}


# ---- first-token watchdog -------------------------------------------------------------------------------------------


def test_a_healthy_call_returns_the_whole_answer_and_its_usage() -> None:
    result = _run(GuardedModel(_model(), first_token_timeout=5))
    assert result.output == Answer(text="done")
    assert result.usage.requests == 1


def test_a_call_that_never_starts_is_a_504_after_the_deadline() -> None:
    started = time.perf_counter()
    with pytest.raises(ModelHTTPError) as caught:
        _run(GuardedModel(_model(first_delay=5), first_token_timeout=0.3))
    assert 0.25 < time.perf_counter() - started < 2
    assert caught.value.status_code == 504
    assert is_transient(caught.value)  # a plain agent run still retries the step


def test_a_stalled_primary_fails_over_to_the_fallback_at_the_deadline() -> None:
    seen: list[ModelSettings | None] = []
    stalled = GuardedModel(_model(first_delay=5), first_token_timeout=0.3)
    fallback = GuardedModel(_Spy(_model(), seen), first_token_timeout=0.3, thinking_cap="low")
    started = time.perf_counter()
    result = _run(FallbackModel(stalled, fallback), ModelSettings(thinking="medium"))
    assert result.output == Answer(text="done")
    assert time.perf_counter() - started < 2
    assert (seen[0] or {}).get("thinking") == "low"  # the primary would have kept medium


def test_the_primary_keeps_its_own_level_when_it_answers() -> None:
    primary_seen: list[ModelSettings | None] = []
    fallback_seen: list[ModelSettings | None] = []
    chain = FallbackModel(
        GuardedModel(_Spy(_model(), primary_seen), first_token_timeout=5),
        GuardedModel(_Spy(_model(), fallback_seen), first_token_timeout=5, thinking_cap="low"),
    )
    _run(chain, ModelSettings(thinking="medium"))
    assert (primary_seen[0] or {}).get("thinking") == "medium"
    assert fallback_seen == []


def test_a_call_that_has_started_answering_is_never_cut_by_the_deadline() -> None:
    """The deadline is for the first token only: a slow healthy answer finishes (the total timeout still bounds it)."""
    result = _run(GuardedModel(_model(first_delay=0.05, gap=0.6), first_token_timeout=0.3))
    assert result.output == Answer(text="done")


def test_every_model_stalling_raises_one_group_that_is_still_transient() -> None:
    chain = FallbackModel(
        GuardedModel(_model(first_delay=5), first_token_timeout=0.2),
        GuardedModel(_model(first_delay=5), first_token_timeout=0.2, thinking_cap="low"),
    )
    with pytest.raises(FallbackExceptionGroup) as caught:
        _run(chain)
    assert [e.status_code for e in caught.value.exceptions if isinstance(e, ModelHTTPError)] == [504, 504]
    assert is_transient(caught.value)


@pytest.mark.parametrize("off", [None, 0, 0.0])
def test_no_deadline_means_the_plain_request_path(off: float | None) -> None:
    result = _run(GuardedModel(_model(), first_token_timeout=off))
    assert result.output == Answer(text="plain")  # the non-streaming function answered, nothing was streamed


def test_a_provider_error_while_opening_still_falls_over_unchanged() -> None:
    def refuse(messages: list[ModelMessage], info: AgentInfo) -> Any:
        raise ModelHTTPError(429, "primary", {"error": {"message": "quota"}})

    async def refuse_stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[Any]:
        raise ModelHTTPError(429, "primary", {"error": {"message": "quota"}})
        yield ""  # pragma: no cover - makes this an async generator

    broken = GuardedModel(FunctionModel(refuse, stream_function=refuse_stream), first_token_timeout=5)
    result = _run(FallbackModel(broken, GuardedModel(_model(), first_token_timeout=5, thinking_cap="low")))
    assert result.output == Answer(text="done")


def test_the_guard_names_the_model_it_wraps() -> None:
    inner = _model()
    guarded = GuardedModel(inner, first_token_timeout=5)
    assert guarded.model_name == inner.model_name
    assert guarded.system == inner.system


def test_a_tool_calling_run_works_through_the_streamed_path() -> None:
    """Astra's research loop calls tools over several turns; each one streams internally and the run completes."""
    from pydantic_ai.messages import ToolReturnPart

    async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[Any]:
        returned = any(isinstance(p, ToolReturnPart) for m in messages for p in getattr(m, "parts", []))
        if returned:
            yield {0: DeltaToolCall(name="final_result", json_args='{"text": "found it"}')}
        else:
            yield {0: DeltaToolCall(name="lookup", json_args='{"query": "boiler"}')}

    agent = Agent(GuardedModel(FunctionModel(stream_function=stream), first_token_timeout=5), output_type=Answer)

    @agent.tool_plain
    def lookup(query: str) -> str:
        return f"rows for {query}"

    result = agent.run_sync("where is the boiler?")
    assert result.output == Answer(text="found it")
    assert result.usage.requests == 2
