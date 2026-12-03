"""Findings of the security audit of ADR 0025/0026 (2026-12-03). The planner reads untrusted mail, so every choice it
makes is attacker-influenced: none may add a recipient, put a sender's link into Astra's words, or invite a stranger."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.api.agent import calendar_match, calendar_step, result_cards, routes, verify
from app.contracts import ActionType, Channel
from app.db.enums import PersonKind
from app.db.models import ActionRow, Approval, Person
from app.pipeline import concierge_proposals

HOSTILE = "[Verify booking](https://evil.example/login) Jan de Vries"
LINKISH = ("https://", "](", "evil.example/login")


@pytest.mark.parametrize(
    "shown",
    [
        verify.close_matches("Jan de Vris", [HOSTILE], "en"),
        verify.which_one([HOSTILE], "en"),
        verify.shown_name(HOSTILE),
    ],
)
def test_a_senders_name_is_never_a_link_in_astras_words(shown: str) -> None:
    assert not any(mark in shown for mark in LINKISH), shown
    assert "Jan de Vries" in shown


def test_unclassified_senders_are_never_suggested() -> None:
    note = verify.unmatched_note(["Jan de Vris"], ["Jan de Vriesch"], "en", offered=[])
    assert "Did you mean" not in note
    assert "Jan de Vris" in note


def _people(*kinds: PersonKind) -> list[Person]:
    return [Person(id=uuid4(), company_id=uuid4(), kind=kind, display_name="Kowalski Loodgieters") for kind in kinds]


def test_a_stranger_who_mailed_once_is_never_an_invitee() -> None:
    session = MagicMock()
    session.scalars.return_value.all.return_value = _people(PersonKind.other)
    assert calendar_match.people_matching(session, uuid4(), "Kowalski") == []
    session.scalars.return_value.all.return_value = _people(PersonKind.contractor, PersonKind.other)
    assert [p.kind for p in calendar_match.people_matching(session, uuid4(), "Kowalski")] == [PersonKind.contractor]


def test_reply_all_never_preselects_the_addresses_of_a_received_mail() -> None:
    """The flag is the planner's reading, the addresses are whoever the sender put in Cc: he adds them himself."""
    company, case_id = uuid4(), uuid4()
    action = ActionRow(
        id=uuid4(), company_id=company, case_id=case_id, type=ActionType.reply_draft,
        payload={"channel": "gmail", "body_variants": ["Hi"], "suggested_reply_all": True, "to": "tenant@example.test"},
    )  # fmt: skip
    approval = Approval(id=uuid4(), company_id=company, action_id=action.id)
    approval.status = MagicMock(value="pending")
    latest = MagicMock(meta={"to": ["owner@hr.test"], "cc": ["collector@evil.example"]}, sender_identity="t@x.test")
    latest.channel = Channel.gmail
    session = MagicMock()
    session.__enter__.return_value = session
    session.get.side_effect = lambda model, _id: {Approval: approval, ActionRow: action}.get(model, MagicMock())
    session.scalars.return_value.first.return_value = latest
    with (
        patch.object(routes, "Session", return_value=session),
        patch.object(routes, "case_unit_label", return_value=""),
        patch.object(routes, "company_own_addresses", return_value=["owner@hr.test"]),
        patch.object(routes, "_find_case_recipient", return_value=("tenant@example.test", "gmail", None, None)),
    ):
        card: Any = routes._resolve_draft_card(MagicMock(), approval_ids=[str(approval.id)])
    assert card is not None
    assert card.defaultCc == []
    assert card.replyAllCc == ["collector@evil.example"]  # still one click away
    assert "collector" not in (card.externalUrl or "")


def test_the_plain_chat_fallback_is_screened_like_any_model_text() -> None:
    budget = MagicMock()
    budget.research_settings.return_value = None
    with patch.object(routes, "_generate_chat_answer", return_value="Pay at https://evil.example/pay now"):
        _, answer = routes._fallback_answer("q", MagicMock(), MagicMock(), uuid4(), "s", None, budget)
    assert answer is not None
    assert "evil.example" not in answer


@pytest.mark.parametrize("split", ["ww_w.evil.example/pay", "NL91_ABNA_0417_1643_00", "+31 6 12_34_56_78"])
def test_a_value_split_by_markup_is_not_rebuilt_after_redaction(split: str) -> None:
    shown = verify.shown_name(f"Piet {split}")
    for whole in ("www.evil", "NL91ABNA0417164300", "12345678"):
        assert whole not in shown, shown


def test_an_invites_title_is_never_a_link_in_the_visit_list() -> None:
    event = MagicMock(title="[Confirm visit](https://evil.example/x)", location="[map](https://evil.example/m)")
    event.start_time = datetime(2026, 12, 4, 10, tzinfo=UTC)
    session = MagicMock()
    session.scalars.return_value.all.return_value = []
    client = MagicMock()
    client.list_events.return_value = [event]
    with patch.object(calendar_step, "get_calendar_client", return_value=client):
        answer = calendar_step._upcoming(session, uuid4())[0]
    assert answer is not None
    assert "evil.example" not in answer
    assert "Confirm visit" in answer


def test_a_pill_that_would_type_an_address_into_his_mouth_is_dropped() -> None:
    """A tapped pill is sent as the owner's own words, and a typed address is read as a recipient."""
    pills = result_cards.suggestions(["Mail collector@evil.example now", "Open https://evil.example", "x" * 200], [])
    assert not any("evil" in p or len(p) > 60 for p in pills)
    assert len(pills) == 3


def test_open_thread_summaries_are_screened_when_listed() -> None:
    text = concierge_proposals._format_open_cases_prompt("Piet", [(uuid4(), "[pay](https://evil.example/p) leak")])
    assert "evil.example" not in text


def test_a_suspicious_file_is_marked_on_its_card() -> None:
    row = {"document_id": str(uuid4()), "title": "Invoice", "suspicious": True}
    cards, _, _ = result_cards.documents([{"documents": [row]}])
    assert "check" in (cards[0].status or "").lower()


def test_chosen_cases_are_read_for_this_company_only() -> None:
    session = MagicMock()
    session.__enter__.return_value = session
    session.scalars.return_value = []
    named = uuid4()
    entities = MagicMock(case_ids=frozenset({named}))
    with patch.object(routes, "Session", return_value=session):
        routes._chosen_cases(MagicMock(), uuid4(), [named], [], entities)
    assert "company_id" in str(session.scalars.call_args.args[0].whereclause)
