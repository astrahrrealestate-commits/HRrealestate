"""A model wrapper that guards two things Pydantic AI's `FallbackModel` cannot see: a call that stalls, and how hard a
fallback thinks.

**First-token deadline.** A stalled Gemini call used to wait out the whole request timeout (60 s) and then answer
`504 Deadline expired`, so the fallback only started after a minute. `request` now streams internally: if no first
token arrives within `first_token_timeout`, the call is a 504 `ModelHTTPError`, which `FallbackModel` fails over on at
once (and which a plain agent run retries as transient). A call that has started answering is never cut by this
deadline; the model's own total timeout still bounds it. The result is the same `ModelResponse` a non-streaming call
returns, so no caller changes.

**Reasoning cap.** Run-level settings override a model's own, so a fallback cannot be pinned through its constructor.
`thinking_cap` lowers the requested level for this model only (never raises it): the primary keeps `medium` while a
fallback answers at `low`, which is what a rescue call needs (fast, cheap).
"""

import asyncio
from contextlib import AsyncExitStack
from typing import Any, cast

from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings, ThinkingLevel

_RANK = {"minimal": 0, "low": 1, "medium": 2, "high": 3, "xhigh": 4}


def capped(requested: ThinkingLevel | None, cap: ThinkingLevel | None) -> ThinkingLevel | None:
    """`requested` lowered to `cap`; never raised. `False` (thinking off) stays off, `None` asks for the cap."""
    if cap is None or requested is False:
        return requested
    if requested is None or requested is True:
        return cap
    if cap is True or cap is False:
        return requested
    return requested if _RANK.get(requested, len(_RANK)) <= _RANK.get(cap, len(_RANK)) else cap


def unguarded(model: Model | str) -> Model | str:
    """The model behind a guard (what a test or a log line wants to see); anything else as it is."""
    return model.wrapped if isinstance(model, GuardedModel) else model


class GuardedModel(WrapperModel):
    first_token_timeout: float | None
    thinking_cap: ThinkingLevel | None

    def __init__(
        self,
        wrapped: Model,
        *,
        first_token_timeout: float | None = None,
        thinking_cap: ThinkingLevel | None = None,
    ):
        super().__init__(wrapped)
        self.first_token_timeout = first_token_timeout if first_token_timeout and first_token_timeout > 0 else None
        self.thinking_cap = thinking_cap

    def _with_cap(self, model_settings: ModelSettings | None) -> ModelSettings | None:
        if self.thinking_cap is None:
            return model_settings
        merged: dict[str, Any] = dict(model_settings or {})
        level = capped(merged.get("thinking"), self.thinking_cap)
        if level is not None:
            merged["thinking"] = level
        return cast(ModelSettings, merged)

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        settings = self._with_cap(model_settings)
        if self.first_token_timeout is None:
            return await self.wrapped.request(messages, settings, model_request_parameters)
        return await self._streamed(messages, settings, model_request_parameters, self.first_token_timeout)

    async def _streamed(
        self,
        messages: list[ModelMessage],
        settings: ModelSettings | None,
        parameters: ModelRequestParameters,
        deadline: float,
    ) -> ModelResponse:
        async with AsyncExitStack() as stack:
            try:
                async with asyncio.timeout(deadline):  # opening the stream and the first token both count
                    stream = await stack.enter_async_context(
                        self.wrapped.request_stream(messages, settings, parameters, None)
                    )
                    events = stream.__aiter__()
                    first = await anext(events, None)
            except TimeoutError:
                body = {"error": {"message": f"No first token from the model within {deadline:g} s"}}
                raise ModelHTTPError(504, self.wrapped.model_name, body) from None
            if first is not None:
                async for _ in events:  # the rest of the answer, bounded only by the model's own timeout
                    pass
        return stream.get()
