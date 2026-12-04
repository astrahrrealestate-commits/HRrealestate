"""Unit tests for adaptive SSE progress tracking and batch-aware ETA calculation."""

from app.api.agent.turn_progress import TurnProgress, estimate_eta_seconds
from app.contracts import ConciergePlan, Intent, PlanStep


def _step(intent: Intent, *, text: str = "do step", calendar_action: str | None = None) -> PlanStep:
    return PlanStep(intent=intent, case_id=None, task_ref=None, text=text, view=None, calendar_action=calendar_action)


def test_estimate_eta_adapts_to_intent_and_parallel_batches() -> None:
    direct = ConciergePlan(
        in_scope=True,
        steps=[_step(Intent.answer)],
        reply="All caught up.",
        needs_research=False,
        suggestions=["Show open tickets", "List active leases", "What should I do first?"],
    )
    assert estimate_eta_seconds(direct) == 1

    shallow = ConciergePlan(
        in_scope=True,
        steps=[_step(Intent.answer)],
        reply=None,
        needs_research=True,
        deep=False,
        suggestions=["Show open tickets", "List active leases", "What should I do first?"],
    )
    assert estimate_eta_seconds(shallow) == 8

    deep = shallow.model_copy(update={"deep": True})
    assert estimate_eta_seconds(deep) == 18

    # Adjacent PARALLEL reads share one ThreadPoolExecutor batch -> max(7, 4) + 1 = 8s (not 11s)
    parallel_reads = ConciergePlan(
        in_scope=True,
        steps=[_step(Intent.query_data), _step(Intent.search_inbox)],
        reply=None,
        suggestions=["Show open tickets", "List active leases", "What should I do first?"],
    )
    assert estimate_eta_seconds(parallel_reads) == 8


def test_turn_progress_tracks_mixed_api_and_run_plan_steps() -> None:
    emitted: list[dict[str, object]] = []
    progress = TurnProgress(emitted.append)
    plan = ConciergePlan(
        in_scope=True,
        steps=[_step(Intent.calendar, calendar_action="book"), _step(Intent.draft_reply)],
        reply=None,
        suggestions=["Show open tickets", "List active leases", "What should I do first?"],
    )

    progress.set_plan(plan, understand_count=1)
    assert emitted[-1]["label"] == "Reading latest message details..."
    assert emitted[-1]["eta_seconds"] == 14  # 3 (calendar) + 7 (draft) + 4 (inline understand)

    progress.mark_understood_one()
    assert emitted[-1]["eta_seconds"] == 10
    assert emitted[-1]["step"] == "Analyzed latest inbound message"

    progress.on_step_event("start:calendar")
    assert "Google Calendar" in str(emitted[-1]["label"])
    progress.on_step_event("done:calendar")
    assert emitted[-1]["step"] == "Checked Google Calendar"
    assert emitted[-1]["eta_seconds"] == 7

    # Simulates run_plan receiving rest_plan with index shifted after calendar was handled separately
    progress.on_step_event("start:draft_reply")
    assert emitted[-1]["label"] == "Preparing draft reply..."
    progress.on_step_event("done:draft_reply")
    assert emitted[-1]["step"] == "Prepared draft reply"
    assert emitted[-1]["eta_seconds"] == 1
