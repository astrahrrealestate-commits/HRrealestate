"""Regression tests for Super Agent API route wiring: page facts, AgentPageState TTL/view check, and turn timings."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.api.agent import routes
from app.api.agent.routes import AskAgentRequest, _answer_turn, _conversation_history, _fresh_matching_page_row
from app.api.agent.turn_budget import TurnBudget
from app.api.v1.auth import Principal
from app.contracts import ConciergePlan, Intent, PageContext, PageView, PlanStep
from app.core.settings import Settings
from app.db.enums import TurnStatus
from app.llm.page_blocks import PagePrompt
from app.pipeline.page_state import PAGE_TTL, page_key


def _settings() -> Settings:
    return Settings(database_url="postgresql+psycopg://u:p@h/db", env="test", _env_file=None)  # type: ignore[call-arg]


def _principal() -> Principal:
    return Principal(
        company_id=uuid4(),
        owner_id=uuid4(),
        email="harjot@example.com",
    )


def _mock_session(*, page_row: object | None = None) -> MagicMock:
    sess = MagicMock()
    sess.__enter__.return_value = sess
    scalars_res = MagicMock()
    scalars_res.all.return_value = []
    scalars_res.first.return_value = page_row
    sess.scalars.return_value = scalars_res
    sess.scalar.return_value = 0
    return sess


def test_fresh_matching_page_row_enforces_ttl_and_view() -> None:
    now = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
    inbox_key = page_key(PageContext(view=PageView.inbox))
    case_key = page_key(PageContext(view=PageView.case, case_id=uuid4()))

    fresh_inbox = SimpleNamespace(
        resolved={"facts": "inbox summary"},
        resolved_at=now - timedelta(seconds=30),
        page_key=inbox_key,
    )
    stale_inbox = SimpleNamespace(
        resolved={"facts": "old inbox"},
        resolved_at=now - PAGE_TTL - timedelta(seconds=5),
        page_key=inbox_key,
    )
    wrong_screen = SimpleNamespace(
        resolved={"facts": "case 123 facts"},
        resolved_at=now - timedelta(seconds=10),
        page_key=case_key,
    )

    assert _fresh_matching_page_row(fresh_inbox, "Omnichannel Inbox", now) is True  # type: ignore[arg-type]
    assert _fresh_matching_page_row(stale_inbox, "Omnichannel Inbox", now) is False  # type: ignore[arg-type]
    assert _fresh_matching_page_row(wrong_screen, "Money Overview", now) is False  # type: ignore[arg-type]


def test_answer_turn_passes_page_prompt_to_run_plan_and_logs_timings() -> None:
    now = datetime.now(UTC)
    inbox_row = SimpleNamespace(
        resolved={"facts": "Active inbox view: 2 unread threads"},
        resolved_at=now,
        page_key=page_key(PageContext(view=PageView.inbox)),
    )
    mock_sess = _mock_session(page_row=inbox_row)
    fake_plan = ConciergePlan(
        in_scope=True,
        steps=[PlanStep(intent=Intent.answer, case_id=None, task_ref=None, text=None, view=None)],
        reply=None,
    )
    fake_resp = routes.AskAgentResponse(
        conversation_id=str(uuid4()),
        answer="Checked.",
        executedAt=now.isoformat(),
    )

    with (
        patch("app.api.agent.routes.Session", return_value=mock_sess),
        patch("app.api.agent.routes.run_agent") as mock_run_agent,
        patch("app.api.agent.routes.run_plan", return_value=[]) as mock_run_plan,
        patch("app.api.agent.routes._finish_agent_response", return_value=fake_resp),
        patch("app.api.agent.routes.log") as mock_log,
    ):
        mock_run_agent.return_value.output = fake_plan
        _answer_turn(
            AskAgentRequest(query="summarize", context="Omnichannel Inbox"),
            MagicMock(),
            _settings(),
            _principal(),
            TurnBudget(60.0),
        )

    assert "page" in mock_run_plan.call_args.kwargs
    page_arg = mock_run_plan.call_args.kwargs["page"]
    assert isinstance(page_arg, PagePrompt)
    assert "Active inbox view: 2 unread threads" in page_arg.facts
    assert mock_run_plan.call_args.kwargs["timer"] is not None

    timing_calls = [c for c in mock_log.info.call_args_list if c.args and c.args[0] == "api.superagent.timings"]
    assert len(timing_calls) == 1
    fields = timing_calls[0].kwargs
    assert {"context_ms", "planner_ms", "total_ms"} <= set(fields)


def test_conversation_history_prefers_db_and_falls_back() -> None:
    now = datetime.now(UTC)
    db_rows = [
        (f"Q{i}", f"A{i}", TurnStatus.done)
        for i in range(1, 10)  # 9 exchanges = 18 lines (> old 6-msg / 4-line caps)
    ]
    with patch("app.api.agent.routes.read_turns.earlier_exchanges", return_value=db_rows):
        got = _conversation_history(
            MagicMock(), uuid4(), uuid4(), before=(now, uuid4()), fallback=["User: old fallback"]
        )
    assert len(got) == 18
    assert got[0] == "owner: Q1"
    assert got[-1] == "assistant: A9"

    with patch("app.api.agent.routes.read_turns.earlier_exchanges", return_value=[]):
        fallback_got = _conversation_history(
            MagicMock(), uuid4(), uuid4(), before=(now, uuid4()), fallback=["User: Bakker", "Assistant: Plumber"]
        )
    assert fallback_got == ["User: Bakker", "Assistant: Plumber"]


def test_chat_and_query_agent_history_windows_raised() -> None:
    from app.superagent.chat import MAX_HISTORY_LINES, history_messages
    from app.tools.query_agent.agent import propose_sql

    assert MAX_HISTORY_LINES == 12
    lines = [f"User: m{i}" for i in range(12)]
    assert len(history_messages(lines)) == 12
    assert callable(propose_sql)
