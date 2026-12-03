"""One Super Agent turn has one time budget (ADR 0025).

The planner, the research loop and the fallbacks used to carry their own timeouts, so a bad turn added them up to
several minutes and a silent request outlived the load balancer (HTTP 504). ADR 0028 sized the budgets to the real
model (a draft alone takes up to ~100 s) and raised every layer around them; `tests/unit/test_gateway_timeouts.py`
fails when one drifts. The research loop and the chat fallback
now get only what is left of the turn, and a turn runs the research loop at most once. Not under the budget: the
planner, drafting, and a plain call's fallback models (its timeout is per model attempt).
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from app.core.settings import Settings

STREAM_TURN_SEC = 270.0  # `/ask/stream`: a status frame every 2 s keeps the connection open
DIRECT_TURN_SEC = 240.0  # `/ask` sends nothing until it is done: stay well under the load balancer idle timeout (400 s)
ANSWER_MARGIN_SEC = 3.0  # cards, storage and the reply itself
MIN_RESEARCH_SEC = 15.0  # less than this cannot both look something up and answer
MIN_CALL_SEC = 8.0  # less than this is not worth starting one more model call
TOO_SLOW = "That took longer than I allow for one question. Ask again, or narrow it to one tenant, property or mail."


@dataclass
class TurnBudget:
    total: float
    clock: Callable[[], float] = time.monotonic
    researched: bool = False
    started: float = field(init=False)

    def __post_init__(self) -> None:
        self.started = self.clock()

    def remaining(self) -> float:
        return max(0.0, self.total - (self.clock() - self.started))

    def research_settings(self, settings: Settings) -> Settings | None:
        """Settings for this turn's one research run, its deadline cut to what is left; None when it already ran or
        too little time is left."""
        left = self.remaining() - ANSWER_MARGIN_SEC
        if self.researched or left < MIN_RESEARCH_SEC:
            return None
        self.researched = True
        return settings.model_copy(update={"super_agent_deadline_sec": min(settings.super_agent_deadline_sec, left)})

    def call_settings(self, settings: Settings) -> Settings | None:
        """Settings for one more plain model call, its timeout cut to what is left; None when there is no time."""
        left = self.remaining() - ANSWER_MARGIN_SEC
        if left < MIN_CALL_SEC:
            return None
        return settings.model_copy(update={"llm_timeout_sec": min(settings.llm_timeout_sec, left)})
