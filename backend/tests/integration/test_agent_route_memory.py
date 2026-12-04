"""Integration tests verifying DB-backed multi-turn memory and rolling summarization in /api/agent routes."""

from unittest.mock import patch

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api.agent.routes import AskAgentRequest, _answer_turn
from app.api.agent.turn_budget import TurnBudget
from app.api.v1.auth import Principal
from app.contracts import ConciergePlan, Intent, PlanStep
from app.core.settings import Settings
from app.db.models import AgentConversation, Company, OwnerAccount
from app.pipeline.concierge_base import StepResult

pytestmark = pytest.mark.integration


def test_multi_turn_route_retains_history_from_postgres_and_summarizes(
    migrated_engine: Engine, test_settings: Settings, committed_company: Company
) -> None:
    with Session(migrated_engine) as s:
        owner = OwnerAccount(
            company_id=committed_company.id,
            display_name="Harjot",
            whatsapp_e164="+31600000001",
            email="harjot-memory@example.com",
        )
        s.add(owner)
        s.commit()
        owner_id = owner.id

    principal = Principal(
        company_id=committed_company.id,
        owner_id=owner_id,
        email="harjot-memory@example.com",
    )
    fake_plan = ConciergePlan(
        in_scope=True,
        steps=[PlanStep(intent=Intent.answer, case_id=None, task_ref=None, text=None, view=None)],
        reply=None,
    )

    prompts_seen: list[str] = []
    histories_seen: list[list[str]] = []
    conv_id: str | None = None

    for idx in range(1, 5):
        answered = [StepResult(Intent.answer, True, f"Answer {idx}", {"answer": f"Reply number {idx}."}, None)]
        with (
            patch("app.api.agent.routes.run_agent") as mock_run_agent,
            patch("app.api.agent.routes.run_plan", return_value=answered) as mock_run_plan,
        ):
            mock_run_agent.return_value.output = fake_plan
            resp = _answer_turn(
                AskAgentRequest(query=f"Question number {idx}", conversation_id=conv_id, history=[]),
                migrated_engine,
                test_settings,
                principal,
                TurnBudget(60.0),
            )
        conv_id = resp.conversation_id
        prompts_seen.append(mock_run_agent.call_args.args[3])
        histories_seen.append(list(mock_run_plan.call_args.kwargs["history"]))

    # Turn 4 (with empty client history=[]) must still see Questions 1..3 & Answers 1..3 from Postgres
    assert "Question number 1" in prompts_seen[-1]
    assert "Answer 1" in prompts_seen[-1]
    assert "Question number 3" in prompts_seen[-1]
    assert any("Question number 1" in h for h in histories_seen[-1])

    # Rolling summary triggered after 3+ exchanges (6+ AgentTurn rows)
    with Session(migrated_engine) as s:
        conv = s.scalar(select(AgentConversation).where(AgentConversation.id == conv_id))
        assert conv is not None
        assert conv.summary
        assert "Question number 1" in conv.summary
