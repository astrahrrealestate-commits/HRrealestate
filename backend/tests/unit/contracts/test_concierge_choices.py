"""The planner's structured choices (spec 2026-12-03): what code used to guess from the owner's words."""

from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.contracts import ConciergePlan, Intent, LookIn, PlanStep

OLD_STORED_PLAN: dict[str, Any] = {
    "in_scope": True,
    "steps": [{"intent": "answer", "case_id": None, "task_ref": None, "text": None, "view": None}],
    "reply": "hello",
}


def test_a_plan_stored_before_the_choices_existed_still_validates() -> None:
    plan = ConciergePlan.model_validate(OLD_STORED_PLAN)
    assert plan.look_in == []
    assert plan.show_cases == []
    assert plan.channel is None
    assert not any((plan.deep, plan.draft_change, plan.to_contractor, plan.reply_all, plan.new_mail, plan.uses_chat))
    assert plan.steps[0].calendar_action is None


def test_the_choices_are_read_from_the_model_output() -> None:
    case_id = uuid4()
    plan = ConciergePlan.model_validate(
        {**OLD_STORED_PLAN, "look_in": ["mail", "web"], "deep": True, "show_cases": [str(case_id)]}
    )
    assert plan.look_in == [LookIn.mail, LookIn.web]
    assert plan.show_cases == [case_id]


@pytest.mark.parametrize(
    "bad",
    [
        {"look_in": ["gmail"]},
        {"channel": "sms"},
    ],
)
def test_a_choice_outside_its_values_is_refused(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ConciergePlan.model_validate({**OLD_STORED_PLAN, **bad})


@pytest.mark.parametrize("model", [ConciergePlan, PlanStep])
def test_a_strict_schema_lists_every_property_as_required(model: type[Any]) -> None:
    schema = model.model_json_schema()
    assert set(schema["required"]) == set(schema["properties"])
    assert "default" not in str(schema["properties"])


def test_a_step_built_without_calendar_fields_keeps_working() -> None:
    step = PlanStep(intent=Intent.calendar, case_id=None, task_ref=None, text="show visits", view=None)
    assert (step.calendar_action, step.person, step.place) == (None, None, None)


def test_one_extra_id_or_a_long_name_trims_the_choice_never_loses_the_plan() -> None:
    ids = [str(uuid4()) for _ in range(5)]
    plan = ConciergePlan.model_validate({**OLD_STORED_PLAN, "show_cases": ids, "not_matched": ["x" * 200] * 4})
    assert [str(i) for i in plan.show_cases] == ids[:3]
    assert plan.not_matched == ["x" * 80] * 3


def test_show_quotes_defaults_to_no_and_old_plans_still_validate() -> None:
    assert ConciergePlan.model_validate(OLD_STORED_PLAN).show_quotes is False
    assert ConciergePlan.model_validate({**OLD_STORED_PLAN, "show_quotes": True}).show_quotes is True
