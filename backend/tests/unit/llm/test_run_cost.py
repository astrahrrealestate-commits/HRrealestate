"""One run is several model requests (retries, tool turns): its cost is their sum, so budgets see all of it."""

from decimal import Decimal
from types import SimpleNamespace
from typing import Any

from pydantic_ai.messages import ModelRequest, ModelResponse

from app.llm.calls import run_cost


class _Priced(ModelResponse):
    def cost(self) -> Any:
        return SimpleNamespace(total_price=Decimal("0.01"))


def _result(*messages: Any) -> Any:
    return SimpleNamespace(new_messages=lambda: list(messages))


def test_every_response_of_a_run_is_paid_for() -> None:
    assert run_cost(_result(_Priced(parts=[]), ModelRequest(parts=[]), _Priced(parts=[]))) == Decimal("0.02")


def test_a_model_without_a_price_costs_nothing_known() -> None:
    assert run_cost(_result(ModelResponse(parts=[], model_name="no-such-model"))) is None
