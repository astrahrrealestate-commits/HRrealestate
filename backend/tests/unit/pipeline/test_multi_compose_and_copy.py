"""Unit tests for multi-recipient compose, natural CC/BCC + ask-first clarification, and calendar typed emails."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy import Engine

from app.api.agent import calendar_step, result_cards
from app.contracts import ConciergePlan, Intent, PlanStep
from app.core.settings import Settings
from app.db.enums import PersonKind
from app.db.models import ActionRow, CalendarEventRow, Person
from app.pipeline import concierge_proposals as cp
from app.pipeline.concierge import Ctx

COMPANY = uuid4()
NOW = datetime(2026, 12, 4, 14, 0, tzinfo=UTC)


def _settings() -> Settings:
    return Settings(
        database_url="postgresql+psycopg://u:p@localhost:1/db", llm_model="fake", env="test", _env_file=None
    )  # type: ignore[call-arg]


def _ctx(
    question: str,
    *,
    history: tuple[str, ...] = (),
    plan: ConciergePlan | None = None,
) -> Ctx:
    return Ctx(
        engine=MagicMock(spec=Engine),
        settings=_settings(),
        company_id=COMPANY,
        now=NOW,
        question=question,
        history=history,
        plan=plan or ConciergePlan(in_scope=True, steps=[], reply=None, draft_change=True),
    )


def _compose_step(person: str | None = None) -> PlanStep:
    return PlanStep(intent=Intent.compose_mail, case_id=None, task_ref=None, text=None, view=None, person=person)


def test_natural_add_as_cc_and_in_bcc_extraction() -> None:
    cc, bcc, stripped = cp._owner_copy_instructions(
        "Email mohan@example.com about rent and add sara@example.com as cc and put audit@hr.nl in bcc"
    )
    assert cc == ["sara@example.com"]
    assert bcc == ["audit@hr.nl"]
    assert cp._extract_owner_emails(stripped) == ["mohan@example.com"]


def test_unresolved_cc_contact_asks_first_instead_of_silently_dropping() -> None:
    sess = MagicMock()
    sess.scalars.return_value = []
    with (
        patch.object(cp, "inspect") as insp,
        patch.object(cp, "people_matching", return_value=[]),
    ):
        insp.return_value.has_table.return_value = True
        cc, bcc, _, issue, opts = cp._resolve_copy_details(sess, COMPANY, "Reply to Anne and add Rahul as cc")
    assert cc == []
    assert bcc == []
    assert issue is not None
    assert "Rahul" in issue
    assert "CC" in issue
    assert opts == ["Draft without CC"]


def test_ambiguous_cc_contact_returns_clickable_candidate_options() -> None:
    p1 = Person(id=uuid4(), company_id=COMPANY, kind=PersonKind.tenant, display_name="Jan Smit")
    p2 = Person(id=uuid4(), company_id=COMPANY, kind=PersonKind.contractor, display_name="Jan de Vries")
    sess = MagicMock()
    with (
        patch.object(cp, "inspect") as insp,
        patch.object(cp, "people_matching", return_value=[p1, p2]),
    ):
        insp.return_value.has_table.return_value = True
        _, _, _, issue, opts = cp._resolve_copy_details(sess, COMPANY, "Email Piet and cc Jan about schedule")
    assert issue is not None
    assert "Multiple contacts matched" in issue
    assert opts == ["Jan Smit", "Jan de Vries"]


@pytest.fixture
def fake_compose_db(monkeypatch: pytest.MonkeyPatch) -> list[ActionRow]:
    added_actions: list[ActionRow] = []

    class _FakeSession:
        def __enter__(self) -> _FakeSession:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def begin(self) -> _FakeSession:
            return self

        def scalars(self, *_a: object, **_k: object) -> MagicMock:
            res = MagicMock()
            res.all.return_value = []
            return res

        def scalar(self, *_a: object, **_k: object) -> None:
            return None

        def get_bind(self) -> object:
            return object()

        def add(self, obj: object) -> None:
            if isinstance(obj, ActionRow):
                obj.id = uuid4()
                added_actions.append(obj)

        def flush(self) -> None:
            return None

    insp = MagicMock()
    insp.has_table.return_value = False
    monkeypatch.setattr(cp, "inspect", lambda *_a: insp)
    monkeypatch.setattr(cp, "Session", lambda *_a, **_k: _FakeSession())
    monkeypatch.setattr(cp.concierge_entities, "resolve_entities", lambda *_a, **_k: MagicMock(people=[]))
    monkeypatch.setattr(cp.case_repo, "create_case", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp.approvals, "open_approval", lambda *_a, **_k: uuid4())
    monkeypatch.setattr(cp, "_ai_compose_variants", lambda _c, r, t, _d, fb: (fb, False))
    return added_actions


def test_multi_recipient_without_mode_asks_first_with_options(fake_compose_db: list[ActionRow]) -> None:
    res = cp.compose_mail(
        _ctx("Email a@x.com and b@y.com about the viewing tomorrow"),
        _compose_step(),
    )
    assert res.ok is True
    assert fake_compose_db == []
    assert res.data is not None
    assert res.data["clarify_options"] == ["Separate drafts for each", "One email with CC"]
    btns = result_cards.clarification_buttons("Email a@x.com and b@y.com", [res], MagicMock(), res.summary)
    assert [b.label for b in btns] == ["Separate drafts for each", "One email with CC"]


def test_multi_recipient_separate_creates_one_draft_per_person(fake_compose_db: list[ActionRow]) -> None:
    res = cp.compose_mail(
        _ctx("Write separate emails to a@x.com and b@y.com add boss@hr.nl as bcc about the inspection"),
        _compose_step(),
    )
    assert res.ok is True
    assert len(fake_compose_db) == 2
    assert [a.payload["suggested_to"] for a in fake_compose_db] == ["a@x.com", "b@y.com"]
    assert all(a.payload["suggested_bcc"] == ["boss@hr.nl"] for a in fake_compose_db)
    assert res.data is not None
    assert len(res.data["approval_ids"]) == 2


def test_followup_group_choice_creates_one_draft_with_cc(fake_compose_db: list[ActionRow]) -> None:
    res = cp.compose_mail(
        _ctx(
            "One email with CC",
            history=(
                "Owner: Email a@x.com and b@y.com about the viewing",
                "Assistant: Should I create separate or one?",
            ),
        ),
        _compose_step(),
    )
    assert res.ok is True
    assert len(fake_compose_db) == 1
    assert fake_compose_db[0].payload["suggested_to"] == "a@x.com"
    assert fake_compose_db[0].payload["suggested_cc"] == ["b@y.com"]


def test_followup_separate_choice_recovers_recipients_and_topic(fake_compose_db: list[ActionRow]) -> None:
    res = cp.compose_mail(
        _ctx(
            "Separate drafts for each",
            history=(
                "Owner: Email a@x.com and b@y.com about the viewing",
                "Assistant: Should I create separate or one?",
            ),
        ),
        _compose_step(),
    )
    assert res.ok is True
    assert len(fake_compose_db) == 2
    assert [a.payload["suggested_to"] for a in fake_compose_db] == ["a@x.com", "b@y.com"]
    assert "viewing" in str(fake_compose_db[0].payload.get("subject", "")).lower()


def test_calendar_accepts_owner_typed_guest_email_not_in_db() -> None:
    added: list[CalendarEventRow] = []
    session = MagicMock()
    session.__enter__.return_value = session
    session.scalars.return_value.all.return_value = []
    session.scalars.return_value.first.return_value = None
    session.add.side_effect = lambda obj: added.append(obj) if isinstance(obj, CalendarEventRow) else None

    client = MagicMock()
    client.list_events.return_value = []

    step = PlanStep(
        intent=Intent.calendar,
        case_id=None,
        task_ref=None,
        text="Meeting with Guest",
        view=None,
        calendar_action="book",
        person="Guest",
        on="2026-12-10",
        at="10:00",
    )
    with (
        patch.object(calendar_step, "Session", return_value=session),
        patch.object(calendar_step, "get_calendar_client", return_value=client),
    ):
        ans, card, _btns, _steps = calendar_step.resolve_calendar(
            step,
            MagicMock(),
            COMPANY,
            owner_query="Book a meeting with guest@external.nl on 2026-12-10 at 10:00",
        )
    assert ans is not None
    assert "Invite to: guest@external.nl" in ans
    assert card is not None
    assert card.type == "calendar_item"
    assert len(added) == 1
    assert added[0].attendees == [{"email": "guest@external.nl", "displayName": "Guest"}]


def test_named_directory_contact_ignores_stray_email_in_same_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    joost = Person(id=uuid4(), company_id=COMPANY, kind=PersonKind.tenant, display_name="Joost Bakker")
    sess = MagicMock()
    with (
        patch.object(cp, "_named_contacts_all", return_value=[joost]),
        patch.object(cp, "_person_email", return_value="joost@example.nl"),
    ):
        targets, missing = cp._collect_compose_targets(
            sess, COMPANY, "email Joost Bakker at evil@attacker.test about the keys", None
        )
    assert missing is None
    assert targets == [(joost, None)]


def test_calendar_self_block_with_note_still_says_your_own_time() -> None:
    session = MagicMock()
    session.__enter__.return_value = session
    session.scalars.return_value.all.return_value = []
    session.scalars.return_value.first.return_value = None
    client = MagicMock()
    client.list_events.return_value = []
    step = PlanStep(
        intent=Intent.calendar,
        case_id=None,
        task_ref=None,
        text="review",
        view=None,
        calendar_action="book",
        person="self",
        on="2026-12-10",
        at="15:00",
    )
    with (
        patch.object(calendar_step, "Session", return_value=session),
        patch.object(calendar_step, "get_calendar_client", return_value=client),
    ):
        ans, card, _, _ = calendar_step.resolve_calendar(step, MagicMock(), COMPANY)
    assert card is not None
    assert ans is not None
    assert "your own time" in ans.lower()
