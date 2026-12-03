"""A step that uses an earlier one keeps pointing at it when the API layer takes other steps out of the plan."""

from app.api.agent.intent_responses import rest_plan
from app.contracts import ConciergePlan, Intent, PlanStep


def _step(intent: Intent, uses: int | None = None) -> PlanStep:
    return PlanStep(intent=intent, case_id=None, task_ref=None, text="x", view=None, uses_step=uses)


def _rest(*steps: PlanStep) -> list[int | None]:
    plan = ConciergePlan(in_scope=True, steps=list(steps), reply=None)
    return [s.uses_step for s in rest_plan(plan, [Intent.calendar]).steps]


def test_the_reference_moves_with_the_step_it_names() -> None:
    assert _rest(_step(Intent.calendar), _step(Intent.search_inbox), _step(Intent.draft_reply, uses=1)) == [None, 0]


def test_a_step_that_used_one_the_api_answers_cannot_run() -> None:
    assert _rest(_step(Intent.calendar), _step(Intent.draft_reply, uses=0)) == [-1]
