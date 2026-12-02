"""Proposer v6 from the dossier (M13 T9): drafts to Harjot's standard, never a canned or generic reply."""

import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api.inbox.routes import _build_drafts
from app.contracts import ActionType, Category, Entities, Suspicious, Understanding, Urgency
from app.core.settings import Settings
from app.db.enums import PersonKind
from app.db.models import ActionRow, Company, ModelCall, UnderstandingRow
from app.llm import fakes
from app.llm.agents.proposer import proposer_spec
from app.pipeline.propose import (
    FALLBACK_RATIONALE,
    NO_REPLY_DRAFTED,
    NO_REPLY_FEEDBACK,
    NO_USABLE_DRAFT,
    load_message,
    propose_for_message,
)
from tests.integration.conversation_support import add_case, add_mail, add_person

pytestmark = pytest.mark.integration
ANOUK, JAN = "anouk@example.test", "jan@bouw.test"
SIGN = "\n\nMet vriendelijke groet,\nHarjot"
GENERIC = "Beste,\n\nDank voor uw bericht. Wij komen er zo snel mogelijk op terug." + SIGN
GOOD = "Beste Anouk,\n\nSinds wanneer lekt de kraan, en bent u donderdag thuis?" + SIGN
Fake = Callable[[str], dict[str, object]]


@pytest.fixture
def settings(test_settings: Settings) -> Settings:
    return test_settings.model_copy(update={"llm_model": "fake"})


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    prompts: list[str] = []
    original = fakes.fake_proposer

    def spy(prompt: str) -> dict[str, object]:
        prompts.append(prompt)
        return original(prompt)

    monkeypatch.setattr(fakes, "fake_proposer", spy)
    return prompts


def _answers(
    monkeypatch: pytest.MonkeyPatch, *replies: list[str] | None, commitments: list[str] | None = None
) -> list[str]:
    """The fake proposer answers each call with the next variants (None: escalate only); returns the prompts."""
    prompts: list[str] = []

    def fake(prompt: str) -> dict[str, object]:
        variants = replies[min(len(prompts), len(replies) - 1)]
        prompts.append(prompt)
        case_id = prompt.split("case_id: ", 1)[1].split("\n", 1)[0]
        actions: list[dict[str, Any]] = [
            {"type": "escalate", "case_id": case_id, "payload": {"kind": "escalate", "reason": "Lek"},
             "rationale": "Emergency", "context_ref": [], "draft_version": 1}
        ]  # fmt: skip
        if variants is not None:
            payload = {"kind": "reply_draft", "channel": "gmail", "subject": None, "body_variants": variants,
                       "commitments": commitments or []}  # fmt: skip
            actions.insert(0, {"type": "reply_draft", "case_id": case_id, "payload": payload, "rationale": "Reply",
                               "context_ref": [], "draft_version": 1})  # fmt: skip
        return {"actions": actions}

    monkeypatch.setattr(fakes, "fake_proposer", fake)
    return prompts


def _understood(engine: Engine, cid: UUID, mid: UUID, urgency: Urgency = Urgency.normal) -> None:
    und = Understanding(
        category=Category.maintenance, intent="Lekkage", urgency=urgency, requires_reply=True, entities=Entities.none(),
        suspicious=Suspicious(flag=False, reason=None), confidence=0.9, sender_role=None, needs_research=False,
        research_questions=[], prompt_version="understanding/v4",
    )  # fmt: skip
    with Session(engine) as s, s.begin():
        s.add(UnderstandingRow(company_id=cid, message_id=mid, category=und.category, urgency=und.urgency,
                               body=und.model_dump(mode="json"), prompt_version=und.prompt_version))  # fmt: skip


def _mail(engine: Engine, cid: UUID, text: str = "De kraan lekt.", urgency: Urgency = Urgency.normal) -> UUID:
    anouk = add_person(engine, cid, "Anouk", ANOUK)
    case = add_case(engine, cid, anouk)
    add_mail(engine, cid, "Eerder: de kraan druppelt.", sender=ANOUK, person_id=anouk, case_id=case, days_ago=3)
    mid = add_mail(engine, cid, text, sender=ANOUK, person_id=anouk, case_id=case)
    _understood(engine, cid, mid, urgency)
    return mid


def _actions(engine: Engine, cid: UUID) -> list[ActionRow]:
    with Session(engine) as s:
        return list(s.scalars(select(ActionRow).where(ActionRow.company_id == cid)))


def test_propose_uses_v6_with_the_dossier_and_records_its_messages(
    migrated_engine: Engine, committed_company: Company, settings: Settings, seen: list[str]
) -> None:
    cid = committed_company.id
    mid = _mail(migrated_engine, cid)
    propose_for_message(migrated_engine, settings, mid)
    assert "<current_message>" in seen[0]
    assert "Eerder: de kraan druppelt." in seen[0]
    with Session(migrated_engine) as s:
        call = s.scalars(select(ModelCall).where(ModelCall.company_id == cid, ModelCall.purpose == "proposer")).one()
    assert call.prompt_version == "v16"
    assert mid in call.message_ids
    assert len(call.message_ids) == 2


def test_owner_redraft_uses_v6_with_the_dossier(migrated_engine: Engine, committed_company: Company) -> None:
    mid = _mail(migrated_engine, committed_company.id)
    loaded = load_message(migrated_engine, mid)
    assert loaded is not None
    assert proposer_spec(loaded.ctx).prompt.key == "proposer/v16"
    assert any("Eerder: de kraan druppelt." in block for block in loaded.ctx.dossier)


def test_role_comes_from_the_mails_sender_not_the_case(migrated_engine: Engine, committed_company: Company) -> None:
    cid = committed_company.id
    anouk = add_person(migrated_engine, cid, "Anouk", ANOUK)
    jan = add_person(migrated_engine, cid, "Jan", JAN, PersonKind.contractor)
    case = add_case(migrated_engine, cid, anouk)
    mid = add_mail(migrated_engine, cid, "Ik kan dinsdag komen.", sender=JAN, person_id=jan, case_id=case)
    _understood(migrated_engine, cid, mid)
    loaded = load_message(migrated_engine, mid)
    assert loaded is not None
    assert loaded.ctx.sender_kind == "contractor"


def test_maintenance_without_brixx_ticket_gets_no_acknowledgement_instruction(
    migrated_engine: Engine, committed_company: Company, settings: Settings, seen: list[str]
) -> None:
    mid = _mail(migrated_engine, committed_company.id)
    propose_for_message(migrated_engine, settings, mid)
    assert "BRIXX work order: none yet" in seen[0]
    without_persona = re.sub(r"<persona>.*?</persona>", "", seen[0], flags=re.S)  # Harjot's own style guide
    assert "acknowledg" not in without_persona.lower()


def test_a_generic_draft_is_redrafted_then_dropped(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    prompts = _answers(monkeypatch, [GENERIC, GENERIC])
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid))
    assert len(prompts) == 2
    assert "<quality_feedback>" in prompts[1]
    kinds = sorted(a.type for a in _actions(migrated_engine, cid))
    assert kinds == sorted([ActionType.escalate, ActionType.notify_owner])
    [note] = [a for a in _actions(migrated_engine, cid) if a.type is ActionType.notify_owner]
    assert note.payload["text"] == NO_USABLE_DRAFT


def test_a_generic_first_draft_is_replaced_by_the_retry(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    prompts = _answers(monkeypatch, [GENERIC, GENERIC], [GOOD, GOOD + " "])
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid))
    assert len(prompts) == 2
    [reply] = [a for a in _actions(migrated_engine, cid) if a.type is ActionType.reply_draft]
    assert reply.payload["body_variants"][0] == GOOD


def test_generic_variants_are_dropped_when_two_good_ones_remain(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    prompts = _answers(monkeypatch, [GOOD, GENERIC], [GOOD, GOOD + " Tot donderdag!"])
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid))
    assert len(prompts) == 2
    [reply] = [a for a in _actions(migrated_engine, cid) if a.type is ActionType.reply_draft]
    assert GENERIC not in reply.payload["body_variants"]
    assert len(reply.payload["body_variants"]) == 2


def test_commitments_are_stored_on_the_payload(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    _answers(monkeypatch, [GOOD, GOOD + " "], commitments=["Plumber on Thursday"])
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid))
    [reply] = [a for a in _actions(migrated_engine, cid) if a.type is ActionType.reply_draft]
    assert reply.payload["commitments"] == ["Plumber on Thursday"]


def test_a_needed_reply_the_model_left_out_is_asked_for_again(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    prompts = _answers(monkeypatch, None, [GOOD, GOOD + " "])
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid))
    assert len(prompts) == 2
    assert NO_REPLY_FEEDBACK in prompts[1]
    [reply] = [a for a in _actions(migrated_engine, cid) if a.type is ActionType.reply_draft]
    assert reply.payload["body_variants"][0] == GOOD


def test_a_reply_missing_twice_tells_harjot_and_keeps_the_escalation(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    prompts = _answers(monkeypatch, None)
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid, urgency=Urgency.emergency))
    assert len(prompts) == 2
    actions = _actions(migrated_engine, cid)
    assert sorted(a.type for a in actions) == sorted([ActionType.escalate, ActionType.notify_owner])
    [note] = [a for a in actions if a.type is ActionType.notify_owner]
    assert note.payload["text"] == NO_REPLY_DRAFTED


def _scripted(monkeypatch: pytest.MonkeyPatch, *calls: list[str] | None) -> list[str]:
    """The fake proposer answers call n with exactly these action types (None: the call fails)."""
    prompts: list[str] = []
    payloads: dict[str, dict[str, Any]] = {
        "reply_draft": {"channel": "gmail", "subject": None, "body_variants": [GOOD, GOOD + " "], "commitments": []},
        "escalate": {"reason": "Lek"},
        "notify_owner": {"text": "Answering service: call them back."},
        "update_case_state": {"new_state": "resolved"},
        "create_reminder": {"due_at": "2026-12-01T09:00:00+01:00", "note": "Check"},
    }

    def fake(prompt: str) -> dict[str, object]:
        kinds = calls[min(len(prompts), len(calls) - 1)]
        prompts.append(prompt)
        if kinds is None:
            return {"actions": []}
        case_id = prompt.split("case_id: ", 1)[1].split("\n", 1)[0]
        return {"actions": [
            {"type": k, "case_id": case_id, "payload": {"kind": k, **payloads[k]}, "rationale": "r",
             "context_ref": [], "draft_version": 1} for k in kinds
        ]}  # fmt: skip

    monkeypatch.setattr(fakes, "fake_proposer", fake)
    return prompts


def _types(engine: Engine, cid: UUID) -> list[ActionType]:
    return sorted(a.type for a in _actions(engine, cid))


def test_a_retry_that_only_replies_keeps_the_first_escalation(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    _scripted(monkeypatch, ["escalate"], ["reply_draft"])
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid, urgency=Urgency.emergency))
    assert _types(migrated_engine, cid) == sorted([ActionType.escalate, ActionType.reply_draft])


def test_a_failing_retry_keeps_the_first_escalation(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    _scripted(monkeypatch, ["escalate"], None)
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid, urgency=Urgency.emergency))
    assert _types(migrated_engine, cid) == sorted([ActionType.escalate, ActionType.notify_owner])
    [note] = [a for a in _actions(migrated_engine, cid) if a.type is ActionType.notify_owner]
    assert note.rationale == FALLBACK_RATIONALE


def test_without_a_reply_the_models_explanation_stays_and_the_case_state_is_not_changed(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    first = ["notify_owner", "update_case_state"]
    _scripted(monkeypatch, first, ["update_case_state", "create_reminder", "create_reminder", "create_reminder"])
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid))
    actions = _actions(migrated_engine, cid)
    assert ActionType.update_case_state not in {a.type for a in actions}
    assert len(actions) == 4
    texts = {a.payload["text"] for a in actions if a.type is ActionType.notify_owner}
    assert texts == {"Answering service: call them back.", NO_REPLY_DRAFTED}


def test_a_retry_that_drafts_anyway_keeps_the_models_warning(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    full = ["reply_draft", "update_case_state", "create_reminder", "create_reminder"]
    _scripted(monkeypatch, ["notify_owner", "escalate"], full)
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid))
    kinds = _types(migrated_engine, cid)
    assert len(kinds) == 4
    assert {ActionType.reply_draft, ActionType.escalate, ActionType.notify_owner} <= set(kinds)


def test_the_fake_proposer_writes_drafts_that_pass_the_standard(
    migrated_engine: Engine, committed_company: Company, settings: Settings
) -> None:
    cid = committed_company.id
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid))
    [reply] = [a for a in _actions(migrated_engine, cid) if a.type is ActionType.reply_draft]
    assert len(reply.payload["body_variants"]) == 2


def test_inbox_without_a_proposal_offers_no_draft_text_and_no_confidence() -> None:
    assert _build_drafts(None, "Anouk") == ([], [], None)


def test_an_emergency_keeps_its_escalation_when_both_drafts_are_generic(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    prompts: list[str] = []
    base = _answers(monkeypatch, [GENERIC, GENERIC])
    first = fakes.fake_proposer

    def drop_escalation_on_retry(prompt: str) -> dict[str, object]:
        out = first(prompt)
        prompts.append(prompt)
        if len(prompts) == 2:
            out["actions"] = [a for a in out["actions"] if a["type"] != "escalate"]  # type: ignore[index,union-attr]
        return out

    monkeypatch.setattr(fakes, "fake_proposer", drop_escalation_on_retry)
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid, urgency=Urgency.emergency))
    assert len(base) == 2
    assert ActionType.escalate in {a.type for a in _actions(migrated_engine, cid)}


def test_the_proposer_call_names_every_message_in_its_dossier_precedents_included(
    migrated_engine: Engine, committed_company: Company
) -> None:
    """Erasure judges a tagged call by its tags: a precedent's message must be among them."""
    from dataclasses import replace

    from app.contracts import Direction
    from app.pipeline import propose_load
    from app.pipeline.conversation import ThreadLine
    from app.pipeline.dossier import Dossier

    precedent = ThreadLine(uuid4(), datetime(2026, 1, 1, tzinfo=UTC), Direction.outbound, "precedent", None, "x")
    base = Dossier(current=replace(precedent, message_id=uuid4()), thread=(), sender_history=(), attachments=(),
                   documents=(), references=(), memory=None, owner_rules=(), waiting=())  # fmt: skip
    d = replace(base, similar_conversations=(precedent,))
    assert precedent.message_id in propose_load._message_ids(d)


CLAIMS_ATTACHMENT = "Beste Anouk,\n\nIn de bijlagen vindt u de 5 stukken: 3 plattegronden en 2 offertes." + SIGN
CLAIMS_PAYMENT = (
    "Beste Anouk,\n\nUw betaling van factuur 26.07.00215 is bijgeschreven; uw factuuradres is aangepast." + SIGN
)


def test_a_draft_claiming_an_attachment_or_a_payment_is_redrafted_with_the_reason(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    prompts = _answers(monkeypatch, [CLAIMS_ATTACHMENT, CLAIMS_PAYMENT], [GOOD, GOOD + " "])
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid, "Betaald, graag controleren."))
    assert len(prompts) == 2
    feedback = prompts[1].split("<quality_feedback>", 1)[1]
    assert "carries no attachments" in feedback
    assert "payment was received" in feedback
    assert "detail was changed" in feedback
    [reply] = [a for a in _actions(migrated_engine, cid) if a.type is ActionType.reply_draft]
    assert reply.payload["body_variants"][0] == GOOD


def test_a_draft_that_keeps_claiming_is_not_offered(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    _answers(monkeypatch, [CLAIMS_ATTACHMENT, CLAIMS_PAYMENT])
    propose_for_message(migrated_engine, settings, _mail(migrated_engine, cid))
    assert [a for a in _actions(migrated_engine, cid) if a.type is ActionType.reply_draft] == []
    [note] = [a for a in _actions(migrated_engine, cid) if a.type is ActionType.notify_owner]
    assert note.payload["text"] == NO_USABLE_DRAFT
