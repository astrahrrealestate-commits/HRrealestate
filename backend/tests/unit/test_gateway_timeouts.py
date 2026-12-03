"""No gateway timeout (HTTP 504) on a long Astra turn: every layer outside the turn waits longer than the turn can run
(ADR 0028). The layers live in different files, so one test reads them all and fails when one drifts."""

import re
from pathlib import Path

import pytest

from app.api.agent import turn_budget
from app.core.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
MARGIN = 30  # seconds a layer waits beyond the one inside it


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def _number(text: str, pattern: str) -> int:
    found = re.search(pattern, text)
    assert found, pattern
    return int(found.group(1).replace("_", ""))


def _idle(path: str) -> int:
    return _number(_read(path), r"idle_timeout\s*=\s*(\d+)")


def test_the_budgets_are_ordered_and_leave_room_for_a_draft() -> None:
    assert turn_budget.DIRECT_TURN_SEC <= turn_budget.STREAM_TURN_SEC
    assert turn_budget.DIRECT_TURN_SEC >= 200  # a draft alone takes up to ~100 s on the real model


@pytest.mark.parametrize("env", ["prod", "stage"])
def test_the_load_balancer_waits_longer_than_any_turn(env: str) -> None:
    idle = _idle(f"terraform/environments/{env}/main.tf")
    assert idle >= turn_budget.STREAM_TURN_SEC + 2 * MARGIN
    assert idle >= turn_budget.DIRECT_TURN_SEC + 2 * MARGIN
    assert idle <= 4000  # what an ALB accepts


def test_the_load_balancer_module_default_is_not_the_60_second_one() -> None:
    text = _read("terraform/modules/alb/variables.tf")
    default = _number(text[text.index('variable "idle_timeout"') :], r"default\s*=\s*(\d+)")
    assert default >= turn_budget.STREAM_TURN_SEC + 2 * MARGIN


def test_the_server_keeps_idle_connections_longer_than_the_load_balancer_does() -> None:
    """A server that closes first lets the balancer reuse a dead connection: a 502 on a random request."""
    keep_alive = _number(_read("backend/docker/Dockerfile"), r"--timeout-keep-alive\W+(\d+)")
    assert keep_alive > max(_idle(f"terraform/environments/{e}/main.tf") for e in ("prod", "stage"))


def test_the_browser_and_its_proxy_wait_longer_than_the_stream_budget() -> None:
    proxy = _number(_read("frontend/src/app/api/agent/ask/stream/route.ts"), r"maxDuration\s*=\s*(\d+)")
    assert proxy >= turn_budget.STREAM_TURN_SEC + MARGIN
    ask_ms = _number(_read("frontend/src/lib/api.ts"), r"ASK_TIMEOUT_MS\s*=\s*([\d_]+)")
    assert ask_ms >= (turn_budget.STREAM_TURN_SEC + MARGIN) * 1000
    window = _number(_read("frontend/src/lib/askRecovery.ts"), r"RECOVERY_WINDOW_MS\s*=\s*([\d_]+)")
    assert window >= turn_budget.STREAM_TURN_SEC * 1000


@pytest.mark.parametrize("env", ["prod", "stage"])
def test_a_research_run_fits_inside_the_turn_and_matches_the_task_definition(env: str) -> None:
    deployed = _number(
        _read(f"terraform/environments/{env}/main.tf"), r'"SUPER_AGENT_DEADLINE_SEC",\s*value\s*=\s*"(\d+)"'
    )
    assert deployed == Settings.model_fields["super_agent_deadline_sec"].default
    assert deployed + turn_budget.ANSWER_MARGIN_SEC < turn_budget.DIRECT_TURN_SEC
