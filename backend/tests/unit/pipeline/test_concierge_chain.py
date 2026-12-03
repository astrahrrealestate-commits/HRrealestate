"""Plan steps run in the order the work needs (ADR 0027): independent reads together, everything else one at a time,
and a step that uses an earlier one only after it."""

import threading
from datetime import UTC, datetime
from typing import Any, cast
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine

from app.contracts import ConciergePlan, Intent, PlanStep
from app.core.settings import Settings
from app.pipeline import concierge, concierge_chain
from app.pipeline.concierge_base import STEP_FAILED, Ctx, StepResult

COMPANY = UUID(int=2)
NOW = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
WAIT = 5.0


def _step(intent: Intent, **kw: Any) -> PlanStep:
    return PlanStep(
        intent=intent,
        case_id=None,
        task_ref=None,
        text=kw.get("text", "x"),
        view=kw.get("view"),
        uses_step=kw.get("uses_step"),
    )


def _run(*steps: PlanStep) -> list[StepResult]:
    plan = ConciergePlan(in_scope=True, steps=list(steps), reply=None)
    return concierge.run_plan(cast(Engine, None), cast(Settings, None), COMPANY, plan, question="q", now=NOW)


def _ok(ctx: Ctx, step: PlanStep) -> StepResult:
    return StepResult(step.intent, True, step.intent.value, None, None)


def test_old_plans_without_the_new_fields_still_validate() -> None:
    old = {"intent": "list_tasks", "case_id": None, "task_ref": None, "text": None, "view": None}
    step = PlanStep.model_validate(old)
    assert (step.uses_step, step.pick) == (None, None)


def test_independent_reads_run_at_the_same_time(monkeypatch: pytest.MonkeyPatch) -> None:
    both = threading.Barrier(2, timeout=WAIT)  # a step run alone would break the barrier and fail

    def meet(ctx: Ctx, step: PlanStep) -> StepResult:
        both.wait()
        return _ok(ctx, step)

    monkeypatch.setitem(concierge._HANDLERS, Intent.search_inbox, meet)
    monkeypatch.setitem(concierge._HANDLERS, Intent.find_document, meet)
    results = _run(_step(Intent.search_inbox), _step(Intent.find_document))
    assert [(r.intent, r.ok) for r in results] == [(Intent.search_inbox, True), (Intent.find_document, True)]


def test_a_change_runs_alone_between_the_reads_around_it(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []

    def record(ctx: Ctx, step: PlanStep) -> StepResult:
        events.append(f"{step.intent.value}:{threading.current_thread() is threading.main_thread()}")
        return _ok(ctx, step)

    for intent in (Intent.search_inbox, Intent.pause, Intent.find_document):
        monkeypatch.setitem(concierge._HANDLERS, intent, record)
    _run(_step(Intent.search_inbox), _step(Intent.pause), _step(Intent.find_document))
    assert events == ["search_inbox:True", "pause:True", "find_document:True"]


def test_results_keep_plan_order_when_a_later_read_finishes_first(monkeypatch: pytest.MonkeyPatch) -> None:
    second_done = threading.Event()

    def slow(ctx: Ctx, step: PlanStep) -> StepResult:
        assert second_done.wait(WAIT)
        return _ok(ctx, step)

    def fast(ctx: Ctx, step: PlanStep) -> StepResult:
        second_done.set()
        return _ok(ctx, step)

    monkeypatch.setitem(concierge._HANDLERS, Intent.search_inbox, slow)
    monkeypatch.setitem(concierge._HANDLERS, Intent.find_document, fast)
    results = _run(_step(Intent.search_inbox), _step(Intent.find_document))
    assert [r.summary for r in results] == ["search_inbox", "find_document"]


def test_a_failure_to_retry_still_reaches_the_caller_from_a_parallel_read(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(ctx: Ctx, step: PlanStep) -> StepResult:
        raise OSError("network down")

    monkeypatch.setitem(concierge._HANDLERS, Intent.search_inbox, broken)
    monkeypatch.setitem(concierge._HANDLERS, Intent.find_document, _ok)
    with pytest.raises(OSError, match="network down"):
        _run(_step(Intent.search_inbox), _step(Intent.find_document))


@pytest.mark.parametrize("uses", [0, 1, -1], ids=["itself", "later", "negative"])
def test_a_step_may_only_use_an_earlier_one(monkeypatch: pytest.MonkeyPatch, uses: int) -> None:
    monkeypatch.setitem(concierge._HANDLERS, Intent.list_tasks, _ok)
    monkeypatch.setitem(concierge._HANDLERS, Intent.list_waiting, _ok)
    first, second = _run(_step(Intent.list_tasks, uses_step=uses), _step(Intent.list_waiting))
    assert first.ok is False
    assert "earlier step" in first.summary
    assert second.ok is True


def test_a_step_after_a_failed_lookup_is_not_run(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[Intent] = []

    def fails(ctx: Ctx, step: PlanStep) -> StepResult:
        return StepResult(step.intent, False, "no", None, None)

    def records(ctx: Ctx, step: PlanStep) -> StepResult:
        ran.append(step.intent)
        return _ok(ctx, step)

    monkeypatch.setitem(concierge._HANDLERS, Intent.search_inbox, fails)
    monkeypatch.setitem(concierge._HANDLERS, Intent.create_task, records)
    results = _run(_step(Intent.search_inbox), _step(Intent.create_task, uses_step=0))
    assert ran == []
    assert results[1].ok is False
    assert "did not work" in results[1].summary


def _search_then_draft() -> tuple[PlanStep, PlanStep]:
    return _step(Intent.search_inbox), _step(Intent.draft_reply, uses_step=0)


def test_an_error_in_the_handover_fails_only_that_step(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(concierge._HANDLERS, Intent.search_inbox, _ok)
    monkeypatch.setattr(concierge_chain, "produced_cases", MagicMock(side_effect=ValueError("bad row")))
    monkeypatch.setattr(concierge_chain, "Session", MagicMock())
    found, drafted = _run(*_search_then_draft())
    assert found.ok is True
    assert (drafted.ok, drafted.summary) == (False, STEP_FAILED)


def test_a_transient_error_in_the_handover_still_retries_the_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(concierge._HANDLERS, Intent.search_inbox, _ok)
    monkeypatch.setattr(concierge_chain, "produced_cases", MagicMock(side_effect=OSError("down")))
    monkeypatch.setattr(concierge_chain, "Session", MagicMock())
    with pytest.raises(OSError, match="down"):
        _run(*_search_then_draft())


def test_reading_a_found_message_never_marks_it_failed_and_retries_transient_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = MagicMock()
    session.__enter__.return_value = session
    session.scalar.side_effect = [uuid4(), None]  # an unread inbound message
    monkeypatch.setattr(concierge_chain, "Session", MagicMock(return_value=session))
    read = MagicMock(side_effect=OSError("provider down"))
    monkeypatch.setattr(concierge_chain.understand, "understand_message", read)
    ctx = Ctx(engine=MagicMock(), settings=MagicMock(), company_id=COMPANY, now=NOW, question="q")
    with pytest.raises(OSError, match="provider down"):
        concierge_chain._read_latest(ctx, uuid4())
    assert read.call_args.kwargs == {"record_failure": False}


def test_a_contact_whose_name_is_screened_away_is_still_named_in_the_invite_wording() -> None:
    from app.api.agent import calendar_step

    assert calendar_step.invitee_label("", None) == "your contact"
    assert calendar_step.invitee_label("Jan de Vries", "loodgieter") == "Jan de Vries (Loodgieter)"
    assert calendar_step.invitee_label("Jan de Vries", None) == "Jan de Vries"
