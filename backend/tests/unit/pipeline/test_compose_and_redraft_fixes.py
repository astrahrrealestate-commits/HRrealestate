"""Unit tests for compose-from-instruction, from_earlier, compose-case named checks, and bare redraft."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import Engine

from app.contracts import ConciergePlan, Intent, PlanStep
from app.core.settings import Settings
from app.db.models import ActionRow
from app.llm.prompts import load_prompt
from app.pipeline import concierge_named
from app.pipeline import concierge_proposals as cp
from app.pipeline.concierge_base import Ctx

COMPANY = uuid4()
NOW = datetime(2026, 12, 5, 11, 53, tzinfo=UTC)


def _settings(llm_model: str = "gemini-test") -> Settings:
    return Settings(
        database_url="postgresql+psycopg://u:p@localhost:1/db", llm_model=llm_model, env="test", _env_file=None
    )  # type: ignore[call-arg]


def test_compose_sends_owner_instruction_not_raw_draft_prose(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, str] = {}

    def fake_run(_e: object, _s: object, _spec: object, prompt: str, _c: object) -> MagicMock:
        seen["prompt"] = prompt
        return MagicMock(
            output=MagicMock(
                variants=[
                    "Hi aDVAITH.G,\n\nPlease message me on WhatsApp.\n\nBest regards,\nHarjot Singh",
                    "Hi aDVAITH.G,\n\nCould you please reach out to me on WhatsApp?\n\nBest regards,\nHarjot Singh",
                ]
            )
        )

    monkeypatch.setattr(cp, "run_agent", fake_run)
    monkeypatch.setattr(cp.approvals, "open_approval", lambda *_a, **_k: uuid4())

    sess = MagicMock()
    sess.get.return_value = None
    ctx = Ctx(
        engine=MagicMock(spec=Engine),
        settings=_settings(),
        company_id=COMPANY,
        now=NOW,
        question="tell him to message me in whatsapp",
        plan=ConciergePlan(in_scope=True, steps=[], reply=None, draft_change=True),
    )
    topic = cp._extract_compose_topic("tell him to message me in whatsapp", "aDVAITH.G")
    _aid, variants, subject, _note, _used = cp._create_compose_action(
        sess,
        ctx,
        recipient_name="aDVAITH.G",
        case_id=uuid4(),
        compose_to=None,
        suggested_to="aDVAITH.G@FWC.co.in",
        cc_addrs=[],
        bcc_addrs=[],
        topic=topic,
        guidance=cp.guidance_for("tell him to message me in whatsapp"),
        used_chat_summary=False,
        agent_summaries=[],
        dossier="",
        includes_chat=False,
    )

    assert subject == "HR Real Estate — WhatsApp"
    assert variants == [
        "Hi aDVAITH.G,\n\nPlease message me on WhatsApp.\n\nBest regards,\nHarjot Singh",
        "Hi aDVAITH.G,\n\nCould you please reach out to me on WhatsApp?\n\nBest regards,\nHarjot Singh",
    ]
    instruction_block = seen["prompt"].split("<instruction>")[1].split("</instruction>")[0]
    draft_block = seen["prompt"].split("<current_draft>")[1].split("</current_draft>")[0]
    assert "tell him to message me in whatsapp" in instruction_block
    assert "tell him to message me in whatsapp" not in draft_block
    assert "Hi aDVAITH.G," in draft_block
    assert "Harjot Singh" in draft_block


def test_v3_and_v4_enhance_style_prompts_forbid_third_person_echo() -> None:
    for spec in (cp.ENHANCE_STYLE, cp.ENHANCE_STYLE_LOOKUP):
        text = load_prompt(spec.prompt).text.lower()
        assert "second person" in text
        assert "third-person" in text


def test_from_earlier_is_false_when_only_recipient_came_from_previous_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    added: list[ActionRow] = []

    class _FakeSession:
        def __enter__(self) -> _FakeSession:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def begin(self) -> _FakeSession:
            return self

        def get_bind(self) -> object:
            return object()

        def scalar(self, *_a: object, **_k: object) -> None:
            return None

        def scalars(self, *_a: object, **_k: object) -> MagicMock:
            res = MagicMock()
            res.all.return_value = []
            return res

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
            settings=_settings("fake"),
            company_id=COMPANY,
            now=NOW,
            question="tell him to message me in whatsapp",
            history=(
                "Owner: draft an emaill to aDVAITH.G@FWC.co.in",
                "Assistant: There's no open thread with aDVAITH.G@FWC.co.in. What should the whole email say?",
                "Owner: tell him to message me in whatsapp",
            ),
            plan=ConciergePlan(in_scope=True, steps=[step], reply=None, draft_change=True),
        ),
        step,
    )
    assert res.ok is True
    assert res.data is not None
    assert res.data["from_earlier"] is False


def test_named_problem_accepts_compose_case_target_email(monkeypatch: pytest.MonkeyPatch) -> None:
    case_id = uuid4()
    fake_case = SimpleNamespace(id=case_id, unit_id=None, primary_person_id=None)
    monkeypatch.setattr(concierge_named.case_repo, "get_case", lambda *_a: fake_case)

    sess = MagicMock()
    sess.scalar.return_value = None  # no MessageRow / CaseLink rows on a brand-new compose case
    sess.scalars.return_value = [
        {"kind": "reply_draft", "channel": "gmail", "compose": True, "suggested_to": "aDVAITH.G@FWC.co.in"}
    ]

    step_same = PlanStep(
        intent=Intent.draft_reply, case_id=case_id, task_ref=None, text=None, view=None, person="aDVAITH.G@FWC.co.in"
    )
    step_other = PlanStep(
        intent=Intent.draft_reply, case_id=case_id, task_ref=None, text=None, view=None, person="other@example.com"
    )
    assert concierge_named.named_problem(sess, COMPANY, step_same, "redraft") is None
    problem = concierge_named.named_problem(sess, COMPANY, step_other, "redraft")
    assert problem is not None
    assert "That case is not about" in problem


def test_bare_redraft_regenerates_pending_compose_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    assert not cp.is_vague_edit("redraft")

    case_id = uuid4()
    old_approval_id = uuid4()
    new_approval_id = uuid4()
    action = SimpleNamespace(
        payload={"compose": True, "suggested_to": "aDVAITH.G@FWC.co.in", "body_variants": ["Old body"]},
        draft_version=1,
    )

    class _FakeSession:
        def __enter__(self) -> _FakeSession:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def execute(self, *_a: object, **_k: object) -> MagicMock:
            res = MagicMock()
            res.first.return_value = (action, old_approval_id)
            return res

        def get_bind(self) -> object:
            return object()

    insp = MagicMock()
    insp.has_table.return_value = False
    monkeypatch.setattr(cp, "inspect", lambda *_a: insp)
    monkeypatch.setattr(cp, "Session", lambda _engine: _FakeSession())
    monkeypatch.setattr(cp, "_latest_inbound", lambda *_a: None)
    monkeypatch.setattr(cp, "_apply_copy_hints", lambda *_a: None)

    seen: dict[str, object] = {}

    def fake_enhance(*_a: object, **kwargs: object) -> SimpleNamespace:
        seen.update(kwargs)
        return SimpleNamespace(
            ok=True, approval_id=new_approval_id, draft_version=2, variants=("New body",), problem=None
        )

    monkeypatch.setattr(cp.enhance, "enhance_draft", fake_enhance)

    step = PlanStep(intent=Intent.draft_reply, case_id=case_id, task_ref=None, text=None, view=None)
    res = cp.draft_reply(
        Ctx(
            engine=MagicMock(spec=Engine),
            settings=_settings(),
            company_id=COMPANY,
            now=NOW,
            question="redraft",
            plan=ConciergePlan(in_scope=True, steps=[step], reply=None, draft_change=False),
        ),
        step,
    )
    assert res.ok is True
    assert res.summary.startswith(cp.REDRAFTED)
    assert seen["instruction"] == "redraft"
    assert seen["current_text"] == "Old body"
