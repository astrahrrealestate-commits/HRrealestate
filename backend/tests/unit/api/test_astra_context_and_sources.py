"""Unit tests for Astra false-source elimination, focus continuity, and draft email follow-ups."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.api.agent.focus import followup_focus_lines, switch_focus
from app.api.agent.portfolio_facts import EMPTY_PORTFOLIO
from app.context.compiler import CONCIERGE_SPEC, compile_concierge_context
from app.contracts import ConciergePlan, Intent, PlanStep
from app.core.settings import Settings
from app.db.enums import PersonKind, TurnStatus
from app.db.models import ActionRow, Person
from app.llm.agents.owner_qa import CaseBrief
from app.main import create_app
from app.pipeline import concierge_proposals as cp
from app.pipeline import concierge_reads
from app.pipeline.concierge_base import Ctx, StepResult
from app.pipeline.concierge_outcome import history_lines
from app.tools.query_agent.agent import QueryAgentResponse
from tests.api_auth import as_owner
from tests.unit.api.test_super_agent_multi_task import _session

SETTINGS = Settings(database_url="postgresql+psycopg://u:p@localhost:1/db", env="dev", _env_file=None)  # type: ignore[call-arg]
COMPANY = uuid4()
NOW = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)


@contextmanager
def _client(plan: ConciergePlan, results: list[StepResult], open_case_id: UUID | None = None) -> Iterator[TestClient]:
    app = as_owner(create_app(SETTINGS, engine=MagicMock()))
    with (
        patch("app.api.agent.routes.Session", return_value=_session()),
        patch("app.api.agent.routes._resolve_request_page", return_value=("open case: foo", open_case_id)),
        patch("app.api.agent.routes.collect_portfolio_snapshot", return_value=EMPTY_PORTFOLIO),
        patch("app.api.agent.routes.run_agent") as planner,
        patch("app.api.agent.routes.run_plan", return_value=results),
        patch("app.api.agent.routes._research_answer", return_value=None),
        patch("app.api.agent.routes._generate_chat_answer", return_value=None),
        TestClient(app) as client,
    ):
        planner.return_value.output = plan
        yield client


def test_unrelated_query_with_open_thread_emits_no_false_source() -> None:
    open_cid = uuid4()
    plan = ConciergePlan(
        in_scope=True,
        steps=[PlanStep(intent=Intent.answer, case_id=None, task_ref=None, text=None, view=None)],
        reply="Good morning! What would you like to check today?",
    )
    results = [StepResult(Intent.answer, True, plan.reply or "", None, None)]
    with (
        patch("app.api.agent.routes._focus_case_sources") as focus_src,
        _client(plan, results, open_case_id=open_cid) as client,
    ):
        data = client.post(
            "/api/agent/ask",
            json={"query": "hi", "thread_key": f"case-{open_cid}"},
        ).json()
    focus_src.assert_not_called()
    assert data["sources"] == []


def test_query_data_emits_database_source() -> None:
    ctx = Ctx(
        engine=MagicMock(spec=Engine), settings=SETTINGS, company_id=COMPANY, now=NOW, question="How many leases?"
    )
    step = PlanStep(intent=Intent.query_data, case_id=None, task_ref=None, text="How many leases?", view=None)
    mock_resp = QueryAgentResponse(
        ok=True,
        answer="There are **3** active leases.",
        sql="SELECT count(*) FROM v_active_leases",
        rows=[{"count": 3}],
        row_count=3,
        duration_ms=12.0,
    )
    with patch("app.tools.query_agent.agent.run_query_agent", return_value=mock_resp):
        res = concierge_reads.query_data(ctx, step)
    assert res.ok
    assert res.data is not None
    assert res.data["sources"] == [
        {"kind": "data", "ref": "query_data", "label": "Portfolio database (3 rows)", "href": None, "trust": None}
    ]


def test_switch_focus_separates_screen_case_from_conversation_case() -> None:
    current = {
        "case_id": "draft-case-9",
        "recipient": "Piet",
        "screen_case_id": "open-screen-1",
        "pending_followup": {"reason": "cc_disambig", "question": "Which Jan?"},
    }
    kept, switched = switch_focus(current, open_case_id="open-screen-1")
    assert switched is False
    assert kept == current

    changed, switched2 = switch_focus(current, open_case_id="open-screen-2")
    assert switched2 is True
    assert changed == {"case_id": "open-screen-2", "screen_case_id": "open-screen-2"}


def test_history_lines_preserves_trailing_followup_question_beyond_cap() -> None:
    body = "Summary sentence. " * 90  # > 1600 chars
    question = "Which category would you like me to focus on first?"
    rows = [("what needs attention?", f"{body}{question}", TurnStatus.done)]
    _, assistant_line = history_lines(rows)
    assert len(assistant_line) <= len("assistant: ") + 1200
    assert assistant_line.endswith(question)


def test_concierge_spec_retains_history_over_data_when_prompt_exceeds_budget() -> None:
    hist_slice = next(s for s in CONCIERGE_SPEC.slices if s.name == "history")
    data_slice = next(s for s in CONCIERGE_SPEC.slices if s.name == "data")
    assert hist_slice.drop_order > data_slice.drop_order

    cases = [CaseBrief(uuid4(), f"Case {i}", "open", "normal", "word " * 300) for i in range(40)]
    lines = ["owner: Email Piet", "assistant: What should it say?"]
    compiled = compile_concierge_context(
        "Ask about keys",
        lines,
        cases,
        [f"task {i} " * 60 for i in range(20)],
        page_facts_text="fact\n" * 6000,
        snapshot="snap " * 3000,
        named_blocks=True,
    )
    assert "What should it say?" in compiled.prompt_text


def test_followup_focus_lines_formats_pending_question() -> None:
    lines = followup_focus_lines(
        {
            "intent": "compose_mail",
            "reason": "cc_disambig",
            "question": "Which Jan should I copy?",
            "original_query": "Email Piet about roof, cc Jan",
            "copy_kind": "cc",
            "options": ["Jan Smit", "Jan de Vries"],
        }
    )
    joined = "\n".join(lines)
    assert "Which Jan should I copy?" in joined
    assert "Email Piet about roof, cc Jan" in joined
    assert "Jan Smit, Jan de Vries" in joined


def test_owner_turns_accepts_postgres_lowercase_prefixes() -> None:
    ctx = Ctx(
        engine=MagicMock(spec=Engine),
        settings=SETTINGS,
        company_id=COMPANY,
        now=NOW,
        question="Ask him for meter reading",
        history=("owner: Write an email to Piet", "assistant: What should the email say?"),
        plan=ConciergePlan(in_scope=True, steps=[], reply=None, draft_change=True),
    )
    assert cp._owner_turns(ctx) == ["Write an email to Piet"]
    assert cp._recent_agent_summaries(ctx) == ["What should the email say?"]


def test_compose_turn2_keeps_own_content_when_recipient_came_from_turn1(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cp, "_resolve_copy_hints", lambda _s, _c, words: ([], [], words))
    ctx = Ctx(
        engine=MagicMock(spec=Engine),
        settings=SETTINGS,
        company_id=COMPANY,
        now=NOW,
        question="Ask him to send the meter reading by Friday",
        history=("owner: Write an email to Piet", "assistant: What should it say?"),
        plan=ConciergePlan(in_scope=True, steps=[], reply=None, draft_change=True),
    )
    topic, _, _ = cp._resolve_compose_topic(
        MagicMock(),
        ctx,
        "Ask him to send the meter reading by Friday",
        cp._owner_turns(ctx),
        "Piet",
        cp.guidance_for(ctx.question),
        [],
        force_prev=True,
    )
    assert "meter reading" in topic.lower()


def test_compose_cc_followup_merges_chosen_contact_and_preserves_recipient_and_topic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    piet = Person(id=uuid4(), company_id=COMPANY, kind=PersonKind.tenant, display_name="Piet Bakker")
    jan_smit = Person(id=uuid4(), company_id=COMPANY, kind=PersonKind.contractor, display_name="Jan Smit")
    jan_vries = Person(id=uuid4(), company_id=COMPANY, kind=PersonKind.contractor, display_name="Jan de Vries")
    added: list[ActionRow] = []

    class _FakeSess:
        def __enter__(self) -> _FakeSess:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def begin(self) -> _FakeSess:
            return self

        def scalars(self, *_a: object, **_k: object) -> MagicMock:
            r = MagicMock()
            r.all.return_value = []
            return r

        def scalar(self, *_a: object, **_k: object) -> None:
            return None

        def get_bind(self) -> object:
            return object()

        def add(self, obj: object) -> None:
            if isinstance(obj, ActionRow):
                obj.id = uuid4()
                added.append(obj)

        def flush(self) -> None:
            return None

    insp = MagicMock()
    insp.has_table.return_value = True
    monkeypatch.setattr(cp, "inspect", lambda *_a: insp)
    monkeypatch.setattr(cp, "Session", lambda *_a, **_k: _FakeSess())
    monkeypatch.setattr(cp.case_repo, "create_case", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp.approvals, "open_approval", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp, "_ai_compose_variants", lambda _c, r, t, _d, fb: (fb, False))
    monkeypatch.setattr(
        cp,
        "_person_compose_context",
        lambda *_a, **_k: ("", []),
    )

    def _people_matching(_s: object, _c: object, q: str) -> list[Person]:
        ql = q.lower()
        if "piet" in ql:
            return [piet]
        if "smit" in ql:
            return [jan_smit]
        if "jan" in ql:
            return [jan_smit, jan_vries]
        return []

    def _person_email(_s: object, _c: object, pid: UUID) -> str | None:
        return {piet.id: "piet@example.nl", jan_smit.id: "jsmit@example.nl", jan_vries.id: "jvries@example.nl"}.get(pid)

    monkeypatch.setattr(cp, "people_matching", _people_matching)
    monkeypatch.setattr(
        cp,
        "_named_contacts_all",
        lambda _s, _c, words, _p: [piet] if "piet" in words.lower() else [],
    )
    monkeypatch.setattr(cp, "_person_email", _person_email)

    step = PlanStep(intent=Intent.compose_mail, case_id=None, task_ref=None, text=None, view=None, person="Piet Bakker")
    turn1 = cp.compose_mail(
        Ctx(
            engine=MagicMock(spec=Engine),
            settings=SETTINGS,
            company_id=COMPANY,
            now=NOW,
            question="Email Piet Bakker about roof repair, cc Jan",
            plan=ConciergePlan(in_scope=True, steps=[step], reply=None, draft_change=True),
        ),
        step,
    )
    assert turn1.data is not None
    assert turn1.data["followup"]["reason"] == "cc_disambig"
    assert added == []

    turn2 = cp.compose_mail(
        Ctx(
            engine=MagicMock(spec=Engine),
            settings=SETTINGS,
            company_id=COMPANY,
            now=NOW,
            question="Jan Smit",
            pending_followup=turn1.data["followup"],
            plan=ConciergePlan(in_scope=True, steps=[step], reply=None, draft_change=True),
        ),
        PlanStep(intent=Intent.compose_mail, case_id=None, task_ref=None, text=None, view=None, person="Jan Smit"),
    )
    assert turn2.ok is True
    assert len(added) == 1
    assert added[0].payload["compose_to"] == "piet@example.nl"
    assert added[0].payload["suggested_cc"] == ["jsmit@example.nl"]
    assert "roof repair" in str(added[0].payload.get("subject", "")).lower()


def test_compose_mail_uses_typed_external_email_when_contact_lacks_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    piet = Person(id=uuid4(), company_id=COMPANY, display_name="Piet Bakker", kind=PersonKind.tenant)
    added: list[ActionRow] = []

    class _FakeSession:
        def __enter__(self) -> _FakeSession:
            return self

        def __exit__(self, *_a: object) -> None:
            pass

        def begin(self) -> _FakeSession:
            return self

        def get_bind(self) -> object:
            return object()

        def scalar(self, *_a: object, **_k: object) -> None:
            return None

        def add(self, obj: object) -> None:
            if isinstance(obj, ActionRow):
                added.append(obj)

        def flush(self) -> None:
            for obj in added:
                if getattr(obj, "id", None) is None:
                    obj.id = uuid4()

    insp = MagicMock()
    insp.has_table.return_value = True
    monkeypatch.setattr(cp, "inspect", lambda *_a: insp)
    monkeypatch.setattr(cp, "Session", lambda _engine: _FakeSession())
    monkeypatch.setattr(cp, "_ai_compose_variants", lambda _c, _r, _t, _d, fb: (fb, False))
    monkeypatch.setattr(cp.approvals, "open_approval", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp.case_repo, "create_case", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp, "people_matching", lambda _s, _c, _q: [piet])
    monkeypatch.setattr(cp, "_named_contacts_all", lambda _s, _c, words, _p: [piet] if "piet" in words.lower() else [])
    monkeypatch.setattr(cp, "_person_email", lambda _s, _c, _pid: None)

    step = PlanStep(intent=Intent.compose_mail, case_id=None, task_ref=None, text=None, view=None, person="Piet Bakker")
    res = cp.compose_mail(
        Ctx(
            engine=MagicMock(spec=Engine),
            settings=SETTINGS,
            company_id=COMPANY,
            now=NOW,
            question="Send an email to Piet Bakker at piet.ext@gmail.com about roof inspection",
            plan=ConciergePlan(in_scope=True, steps=[step], reply=None, draft_change=True),
        ),
        step,
    )
    assert res.ok is True
    assert len(added) == 1
    assert added[0].payload["compose_to"] is None
    assert added[0].payload["suggested_to"] == "piet.ext@gmail.com"
    assert res.data is not None
    assert res.data["details_removed"] is False
    assert "[redacted]" not in " ".join(added[0].payload["body_variants"]).lower()
    assert "roof inspection" in str(added[0].payload.get("subject", "")).lower()


def test_compose_mail_preserves_topic_across_two_turn_external_email_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    added: list[ActionRow] = []

    class _FakeSession:
        def __enter__(self) -> _FakeSession:
            return self

        def __exit__(self, *_a: object) -> None:
            pass

        def begin(self) -> _FakeSession:
            return self

        def get_bind(self) -> object:
            return object()

        def scalar(self, *_a: object, **_k: object) -> None:
            return None

        def add(self, obj: object) -> None:
            if isinstance(obj, ActionRow):
                added.append(obj)

        def flush(self) -> None:
            for obj in added:
                if getattr(obj, "id", None) is None:
                    obj.id = uuid4()

    insp = MagicMock()
    insp.has_table.return_value = True
    monkeypatch.setattr(cp, "inspect", lambda *_a: insp)
    monkeypatch.setattr(cp, "Session", lambda _engine: _FakeSession())
    monkeypatch.setattr(cp, "_ai_compose_variants", lambda _c, _r, _t, _d, fb: (fb, False))
    monkeypatch.setattr(cp.approvals, "open_approval", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp.case_repo, "create_case", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp, "people_matching", lambda *_a, **_k: [])
    monkeypatch.setattr(cp, "_named_contacts_all", lambda *_a, **_k: [])
    monkeypatch.setattr(cp, "_named_contact", lambda *_a, **_k: None)

    step = PlanStep(intent=Intent.compose_mail, case_id=None, task_ref=None, text=None, view=None)
    turn1 = cp.compose_mail(
        Ctx(
            engine=MagicMock(spec=Engine),
            settings=SETTINGS,
            company_id=COMPANY,
            now=NOW,
            question="Email Sarah about roof inspection tomorrow",
            plan=ConciergePlan(in_scope=True, steps=[step], reply=None, draft_change=True),
        ),
        step,
    )
    assert turn1.ok is True
    assert turn1.data is not None
    assert turn1.data.get("needs_recipient") is True
    assert added == []

    # Turn 2 supplies only the external email address (and planner did not mark content_earlier=True).
    turn2 = cp.compose_mail(
        Ctx(
            engine=MagicMock(spec=Engine),
            settings=SETTINGS,
            company_id=COMPANY,
            now=NOW,
            question="sarah@external.com",
            history=("owner: Email Sarah about roof inspection tomorrow", f"assistant: {turn1.summary}"),
            plan=ConciergePlan(in_scope=True, steps=[step], reply=None, draft_change=False, content_earlier=False),
        ),
        step,
    )
    assert turn2.ok is True
    assert len(added) == 1
    assert added[0].payload["suggested_to"] == "sarah@external.com"
    assert added[0].payload["compose_to"] is None
    assert turn2.data is not None
    assert turn2.data["details_removed"] is False
    assert "roof inspection" in str(added[0].payload.get("subject", "")).lower()
    assert "[redacted]" not in " ".join(added[0].payload["body_variants"]).lower()


def test_enhance_compose_supports_suggested_to_external_recipient() -> None:
    from app.contracts import ActionType, Urgency
    from app.db.enums import ActionStatus, ApprovalStatus
    from app.pipeline import enhance

    cid = COMPANY
    case_id = uuid4()
    action_id = uuid4()
    approval_id = uuid4()
    action = ActionRow(
        id=action_id,
        company_id=cid,
        case_id=case_id,
        type=ActionType.reply_draft,
        status=ActionStatus.pending_approval,
        payload={
            "kind": "reply_draft",
            "channel": "gmail",
            "compose": True,
            "compose_to": None,
            "suggested_to": "sarah@external.com",
            "subject": "HR Real Estate — roof inspection",
            "body_variants": ["Hi Sarah, roof inspection tomorrow at 10am."],
            "commitments": [],
        },
        rationale="test",
        draft_version=1,
        prompt_version="compose/v1",
        context_ref=[],
    )

    class _FakeExecResult:
        def first(self) -> tuple[ActionRow, UUID, Urgency]:
            return (action, approval_id, Urgency.normal)

    class _FakeSession:
        def __enter__(self) -> _FakeSession:
            return self

        def __exit__(self, *_a: object) -> None:
            pass

        def execute(self, *_a: object, **_k: object) -> _FakeExecResult:
            return _FakeExecResult()

    assert ApprovalStatus.pending
    assert ActionType.reply_draft
    fake_settings = SETTINGS.model_copy(update={"llm_model": "fake"})
    with patch.object(enhance, "Session", lambda _engine: _FakeSession()):
        res = enhance._enhance_compose_draft(
            MagicMock(spec=Engine),
            fake_settings,
            cid,
            case_id,
            "Make it shorter",
            "Hi Sarah, roof inspection tomorrow at 10am.",
            datetime.now(UTC),
            preview=True,
        )
    assert res is not None
    assert res.ok is True
    assert res.preview is True


def test_compose_subject_strips_hesitation_filler_and_defaults_to_english(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.pipeline import concierge_proposals as cp
    from app.pipeline.concierge_base import Ctx

    added: list[ActionRow] = []

    class _FakeSession:
        def __enter__(self) -> _FakeSession:
            return self

        def __exit__(self, *_a: object) -> None:
            pass

        def begin(self) -> _FakeSession:
            return self

        def get_bind(self) -> object:
            return object()

        def scalar(self, *_a: object, **_k: object) -> None:
            return None

        def get(self, *_a: object, **_k: object) -> None:
            return None

        def add(self, obj: object) -> None:
            if isinstance(obj, ActionRow):
                added.append(obj)

        def flush(self) -> None:
            for obj in added:
                if getattr(obj, "id", None) is None:
                    obj.id = uuid4()

    insp = MagicMock()
    insp.has_table.return_value = True
    monkeypatch.setattr(cp, "inspect", lambda *_a: insp)
    monkeypatch.setattr(cp, "Session", lambda _engine: _FakeSession())
    monkeypatch.setattr(cp, "_ai_compose_variants", lambda _c, _r, _t, _d, fb: (fb, False))
    monkeypatch.setattr(cp.approvals, "open_approval", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp.case_repo, "create_case", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp, "people_matching", lambda *_a, **_k: [])
    monkeypatch.setattr(cp, "_named_contacts_all", lambda *_a, **_k: [])
    monkeypatch.setattr(cp, "_named_contact", lambda *_a, **_k: None)

    step = PlanStep(intent=Intent.compose_mail, case_id=None, task_ref=None, text=None, view=None)
    res = cp.compose_mail(
        Ctx(
            engine=MagicMock(spec=Engine),
            settings=SETTINGS,
            company_id=COMPANY,
            now=NOW,
            question="Email advaith.g@fwc.co.in hmm may be warm invite nexora event",
            plan=ConciergePlan(in_scope=True, steps=[step], reply=None, draft_change=True),
        ),
        step,
    )
    assert res.ok is True
    assert len(added) == 1
    assert added[0].payload["subject"] == "HR Real Estate — Warm Invite Nexora Event"
    assert str(added[0].payload["body_variants"][0]).startswith("Hi advaith.g,")


def test_case_cards_and_thread_links_avoid_vague_placeholders() -> None:
    from app.api.agent import portfolio_facts, result_cards

    draft_brief = CaseBrief(
        case_id=uuid4(),
        label="Draft to advaith@example.com · General (administration)",
        state="open",
        urgency="normal",
        summary="",
    )
    card = result_cards.case_card(MagicMock(), COMPANY, draft_brief, "")
    assert card.badgeLabel == "DRAFT"
    assert "General (administration)" not in (card.title or "")
    assert "Active case in queue" not in (card.body or "")

    unknown_brief = CaseBrief(
        case_id=uuid4(),
        label="Unknown sender · General (administration)",
        state="open",
        urgency="normal",
        summary="Nexora event invitation draft",
    )
    btns = result_cards.thread_link_buttons([unknown_brief])
    assert len(btns) == 1
    assert "Unknown sender" not in btns[0].label

    snap = portfolio_facts.PortfolioSnapshot(
        total_open=3,
        open_by_category={"administration": 3},
        total_needs_reply=0,
        needs_reply_by_category={},
        awaiting_reply_case_ids=frozenset(),
        pending_approvals=3,
        overdue_tasks=0,
        overdue_waits=0,
    )
    rendered = portfolio_facts.render_portfolio_facts(snap)
    assert "No inbound tenant or contractor messages need a reply" in rendered


def test_compose_matches_underscore_typo_contact_and_cleans_subject(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app.pipeline import concierge_entities
    from app.pipeline import concierge_proposals as cp
    from app.pipeline.concierge_base import Ctx

    kanak_seedicon = Person(
        id=uuid4(),
        company_id=COMPANY,
        kind=PersonKind.contractor,
        display_name="Kanak Chougule_Seedicon",
    )
    kanak_notes = Person(
        id=uuid4(),
        company_id=COMPANY,
        kind=PersonKind.other,
        display_name="Kanak Chougule (via Notes)",
    )
    jan = Person(id=uuid4(), company_id=COMPANY, kind=PersonKind.tenant, display_name="Jan")

    emails = {
        kanak_seedicon.id: "kanak.c@seedicon.com",
        kanak_notes.id: "harjotij@gmail.com",
        jan.id: "jan@example.test",
    }
    added: list[ActionRow] = []

    class _FakeSession:
        def __init__(self, people: list[Person]) -> None:
            self._people = people

        def __enter__(self) -> _FakeSession:
            return self

        def __exit__(self, *_a: object) -> None:
            pass

        def begin(self) -> _FakeSession:
            return self

        def get_bind(self) -> object:
            return object()

        def scalars(self, *_a: object, **_k: object) -> list[Person]:
            return list(self._people)

        def scalar(self, *_a: object, **_k: object) -> None:
            return None

        def execute(self, *_a: object, **_k: object) -> object:
            return SimpleNamespace(all=lambda: [])

        def get(self, *_a: object, **_k: object) -> None:
            return None

        def add(self, obj: object) -> None:
            if isinstance(obj, ActionRow):
                added.append(obj)

        def flush(self) -> None:
            for obj in added:
                if getattr(obj, "id", None) is None:
                    obj.id = uuid4()

    insp = MagicMock()
    insp.has_table.return_value = True
    monkeypatch.setattr(cp, "inspect", lambda *_a: insp)
    monkeypatch.setattr(cp, "Session", lambda _engine: _FakeSession([kanak_notes, kanak_seedicon, jan]))
    monkeypatch.setattr(
        concierge_entities,
        "resolve_entities",
        lambda _s, _c, _w, **_k: SimpleNamespace(
            people=(
                SimpleNamespace(id=kanak_notes.id, label="Kanak Chougule (via Notes)", facts=()),
                SimpleNamespace(id=kanak_seedicon.id, label="Kanak Chougule_Seedicon", facts=()),
            ),
            units=(),
            cases=(),
            tasks=(),
        ),
    )
    monkeypatch.setattr(cp, "_person_email", lambda _s, _c, pid: emails.get(pid))
    monkeypatch.setattr(cp, "_ai_compose_variants", lambda _c, _r, _t, _d, fb: (fb, False))
    monkeypatch.setattr(cp.approvals, "open_approval", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp.case_repo, "create_case", lambda *_a, **_k: uuid4())

    question = (
        "hey I want you to send an email to kanak chogule from seedicon, "
        "start a new email thread for a business proposal"
    )
    step = PlanStep(intent=Intent.compose_mail, case_id=None, task_ref=None, text=None, view=None)
    res = cp.compose_mail(
        Ctx(
            engine=MagicMock(spec=Engine),
            settings=SETTINGS,
            company_id=COMPANY,
            now=NOW,
            question=question,
            plan=ConciergePlan(in_scope=True, steps=[step], reply=None, draft_change=True),
        ),
        step,
    )
    assert res.ok is True
    assert len(added) == 1
    assert added[0].payload["compose_to"] == "kanak.c@seedicon.com"
    assert added[0].payload["subject"] == "HR Real Estate — Business Proposal"

    # Guard: "January" must never match contact "Jan"
    assert cp._contact_match_rank("email the plumber about January", jan, "jan@example.test") is None


def test_two_turn_compose_fallback_strips_recipient_phrase_and_cleans_subject(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.pipeline import concierge_proposals as cp
    from app.pipeline.concierge_base import Ctx

    added: list[ActionRow] = []

    class _FakeSession:
        def __enter__(self) -> _FakeSession:
            return self

        def __exit__(self, *_a: object) -> None:
            pass

        def begin(self) -> _FakeSession:
            return self

        def get_bind(self) -> object:
            return object()

        def scalar(self, *_a: object, **_k: object) -> None:
            return None

        def get(self, *_a: object, **_k: object) -> None:
            return None

        def add(self, obj: object) -> None:
            if isinstance(obj, ActionRow):
                added.append(obj)

        def flush(self) -> None:
            for obj in added:
                if getattr(obj, "id", None) is None:
                    obj.id = uuid4()

    insp = MagicMock()
    insp.has_table.return_value = True
    monkeypatch.setattr(cp, "inspect", lambda *_a: insp)
    monkeypatch.setattr(cp, "Session", lambda _engine: _FakeSession())
    monkeypatch.setattr(cp, "_ai_compose_variants", lambda _c, _r, _t, _d, fb: (fb, False))
    monkeypatch.setattr(cp.approvals, "open_approval", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp.case_repo, "create_case", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp, "people_matching", lambda *_a, **_k: [])
    monkeypatch.setattr(cp, "_named_contacts_all", lambda *_a, **_k: [])
    monkeypatch.setattr(cp, "_named_contact", lambda *_a, **_k: None)

    step = PlanStep(intent=Intent.compose_mail, case_id=None, task_ref=None, text=None, view=None)
    turn1 = (
        "hey I want you to send an email to kanak chogule from seedicon, "
        "start a new email thread for a business proposal"
    )
    res = cp.compose_mail(
        Ctx(
            engine=MagicMock(spec=Engine),
            settings=SETTINGS,
            company_id=COMPANY,
            now=NOW,
            question="kanak.c@seedicon.com",
            history=(f"Owner: {turn1}", "Agent: Who should I send this email to?"),
            plan=ConciergePlan(in_scope=True, steps=[step], reply=None, draft_change=True),
        ),
        step,
    )
    assert res.ok is True
    assert len(added) == 1
    assert added[0].payload["suggested_to"] == "kanak.c@seedicon.com"
    assert added[0].payload["subject"] == "HR Real Estate — Business Proposal"
