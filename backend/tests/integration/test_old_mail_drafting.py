"""Drafting and enhancing on old mail: it is analysed when asked for, answers the right message, knows how old it is
and never hands back a stale or canned draft."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api import on_demand
from app.api.contacts import routes as contacts
from app.contracts import ActionType, Category, Channel, Entities, Suspicious, Understanding, Urgency
from app.contracts.enhance import EnhancePlan
from app.core.errors import AgentFailedError
from app.core.settings import Settings
from app.db.enums import ActionStatus, LinkMethod, PipelineStatus
from app.db.models import ActionRow, Case, CaseLink, ChannelIdentity, Company, MessageRow, ModelCall, UnderstandingRow
from app.llm import fakes
from app.pipeline import enhance, link, understand
from app.pipeline.enhance import enhance_draft
from app.pipeline.propose import propose_for_message
from tests.integration.conversation_support import NOW, add_case, add_mail, add_person

pytestmark = pytest.mark.integration
ANOUK = "anouk@example.test"
SIGN = "\n\nMet vriendelijke groet,\nHarjot"
FIRST = "Beste Anouk,\n\nSinds wanneer lekt de kraan, en bent u donderdag thuis?" + SIGN
SECOND = "Beste Anouk,\n\nKunt u een foto van de kraan sturen en zeggen wanneer u thuis bent?" + SIGN


@pytest.fixture
def settings(test_settings: Settings) -> Settings:
    return test_settings.model_copy(update={"llm_model": "fake"})


@pytest.fixture
def prompts(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    def fake(prompt: str) -> dict[str, Any]:
        seen.append(prompt)
        case_id = prompt.split("case_id: ", 1)[1].split("\n", 1)[0]
        payload = {"kind": "reply_draft", "channel": "gmail", "subject": None, "body_variants": [FIRST, SECOND],
                   "commitments": []}  # fmt: skip
        return {"actions": [{"type": "reply_draft", "case_id": case_id, "payload": payload, "rationale": "Reply",
                             "context_ref": [], "draft_version": 1}]}  # fmt: skip

    monkeypatch.setattr(fakes, "fake_proposer", fake)
    return seen


def _understood(engine: Engine, cid: UUID, mid: UUID) -> None:
    und = Understanding(
        category=Category.maintenance, intent="Lekkage", urgency=Urgency.normal, requires_reply=True,
        entities=Entities.none(), suspicious=Suspicious(flag=False, reason=None), confidence=0.9, sender_role=None,
        needs_research=False, research_questions=[], prompt_version="understanding/v4",
    )  # fmt: skip
    with Session(engine) as s, s.begin():
        s.add(UnderstandingRow(company_id=cid, message_id=mid, category=und.category, urgency=und.urgency,
                               body=und.model_dump(mode="json"), prompt_version=und.prompt_version))  # fmt: skip


def _case_mail(engine: Engine, cid: UUID, days_ago: float = 0) -> tuple[UUID, UUID, UUID]:
    """(person, case, inbound mail) of an analysed mail."""
    person = add_person(engine, cid, "Anouk", ANOUK)
    case = add_case(engine, cid, person)
    mid = add_mail(engine, cid, "De kraan lekt.", sender=ANOUK, person_id=person, case_id=case, days_ago=days_ago)
    _understood(engine, cid, mid)
    return person, case, mid


def _drafted_for(engine: Engine, cid: UUID) -> list[ActionRow]:
    with Session(engine) as s:
        query = select(ActionRow).where(ActionRow.company_id == cid, ActionRow.type == ActionType.reply_draft)
        return list(s.scalars(query.order_by(ActionRow.created_at)))


def _principal(cid: UUID) -> Any:
    return SimpleNamespace(company_id=cid)


def _generate(
    engine: Engine, settings: Settings, cid: UUID, person: UUID, mid: UUID, guidance: str | None = None
) -> Any:
    body = contacts.GenerateDraftsRequest(guidance=guidance)
    return contacts.generate_email_drafts(str(person), str(mid), body, engine, settings, _principal(cid))


def test_old_mail_that_was_never_analysed_can_still_be_enhanced(
    migrated_engine: Engine, committed_company: Company, settings: Settings, prompts: list[str]
) -> None:
    cid = committed_company.id
    person = add_person(migrated_engine, cid, "Anouk", ANOUK)
    mid = add_mail(migrated_engine, cid, "De kraan lekt.", sender=ANOUK, person_id=person, days_ago=200, history=True)
    res = contacts.enhance_email_draft(
        str(person), str(mid), contacts.EnhanceContactDraftRequest(), migrated_engine, settings, _principal(cid)
    )
    assert res.ok, res.problem
    with Session(migrated_engine) as s:
        assert s.scalar(select(CaseLink.id).where(CaseLink.message_id == mid)) is not None
        assert s.scalar(select(UnderstandingRow.id).where(UnderstandingRow.message_id == mid)) is not None


def test_enhance_never_answers_our_own_sent_mail(
    migrated_engine: Engine, committed_company: Company, settings: Settings, prompts: list[str]
) -> None:
    cid = committed_company.id
    _, case, mid = _case_mail(migrated_engine, cid, days_ago=30)
    sent = add_mail(migrated_engine, cid, "Wij kijken ernaar.", sender=ANOUK, case_id=case, days_ago=29,
                    outbound_to=[ANOUK], history=True)  # fmt: skip
    res = enhance_draft(migrated_engine, settings, cid, case, message_id=sent)
    assert res.ok, res.problem
    assert _drafted_for(migrated_engine, cid)[-1].context_ref == [mid]


def test_enhance_on_a_thread_with_only_our_mail_says_so(
    migrated_engine: Engine, committed_company: Company, settings: Settings, prompts: list[str]
) -> None:
    cid = committed_company.id
    case = add_case(migrated_engine, cid, add_person(migrated_engine, cid, "Anouk", ANOUK))
    add_mail(migrated_engine, cid, "Ter info.", sender=ANOUK, case_id=case, outbound_to=[ANOUK])
    res = enhance_draft(migrated_engine, settings, cid, case)
    assert not res.ok
    assert "no incoming message" in (res.problem or "")
    assert prompts == []


def test_a_draft_being_edited_is_refused_before_any_model_call(
    migrated_engine: Engine, committed_company: Company, settings: Settings, prompts: list[str]
) -> None:
    cid = committed_company.id
    _, case, mid = _case_mail(migrated_engine, cid)
    with Session(migrated_engine) as s, s.begin():
        s.add(ActionRow(company_id=cid, case_id=case, type=ActionType.reply_draft,
                        payload={"kind": "reply_draft", "channel": "gmail", "body_variants": [FIRST]}, rationale="x",
                        context_ref=[mid], draft_version=1, status=ActionStatus.pending_approval))  # fmt: skip
    res = enhance_draft(migrated_engine, settings, cid, case, message_id=mid)
    assert not res.ok
    assert prompts == []
    with Session(migrated_engine) as s:
        assert list(s.scalars(select(ModelCall.id).where(ModelCall.company_id == cid))) == []


def test_the_proposer_is_told_how_old_the_mail_is(
    migrated_engine: Engine, committed_company: Company, settings: Settings, prompts: list[str]
) -> None:
    cid = committed_company.id
    _, _, mid = _case_mail(migrated_engine, cid, days_ago=120)
    propose_for_message(migrated_engine, settings, mid)
    head = prompts[0].split("</case>", 1)[0]
    sent = (NOW - timedelta(days=120)).astimezone(ZoneInfo("Europe/Amsterdam")).date()
    assert f"received: {sent}" in head
    assert "today: " in head
    assert "days_since_received: 120" in head or "days_since_received: 121" in head


def test_generate_drafts_never_returns_a_draft_that_was_already_decided(
    migrated_engine: Engine, committed_company: Company, settings: Settings, prompts: list[str]
) -> None:
    cid = committed_company.id
    person, case, mid = _case_mail(migrated_engine, cid, days_ago=60)
    with Session(migrated_engine) as s, s.begin():
        s.add(ActionRow(company_id=cid, case_id=case, type=ActionType.reply_draft,
                        payload={"kind": "reply_draft", "channel": "gmail", "body_variants": ["Oude tekst."]},
                        rationale="x", context_ref=[mid], draft_version=1, status=ActionStatus.rejected))  # fmt: skip
    res = _generate(migrated_engine, settings, cid, person, mid)
    assert [d.body for d in res.drafts] == [FIRST.strip(), SECOND.strip()]


def test_generate_drafts_applies_guidance_over_an_existing_draft(
    migrated_engine: Engine, committed_company: Company, settings: Settings, prompts: list[str]
) -> None:
    cid = committed_company.id
    person, _, mid = _case_mail(migrated_engine, cid)
    propose_for_message(migrated_engine, settings, mid)
    _generate(migrated_engine, settings, cid, person, mid, guidance="korter")
    assert len(prompts) == 2
    assert "<owner_guidance>" in prompts[1]


def test_whatsapp_drafts_are_never_canned_text(
    migrated_engine: Engine, committed_company: Company, settings: Settings, prompts: list[str]
) -> None:
    cid = committed_company.id
    person = add_person(migrated_engine, cid, "Anouk", ANOUK)
    with Session(migrated_engine) as s:
        assert list(s.scalars(select(ChannelIdentity.id).where(ChannelIdentity.person_id == person)))
    res = contacts.generate_whatsapp_drafts(
        str(person), contacts.GenerateDraftsRequest(), migrated_engine, settings, _principal(cid)
    )
    assert res.drafts == []


def test_a_linked_mail_whose_analysis_never_ran_is_read_before_drafting(
    migrated_engine: Engine, committed_company: Company, settings: Settings, prompts: list[str]
) -> None:
    cid = committed_company.id
    person = add_person(migrated_engine, cid, "Anouk", ANOUK)
    case = add_case(migrated_engine, cid, person)
    mid = add_mail(migrated_engine, cid, "De kraan lekt.", sender=ANOUK, person_id=person, case_id=case, days_ago=90)
    res = enhance_draft(migrated_engine, settings, cid, case, message_id=mid)
    assert res.ok, res.problem


def test_another_companys_message_is_never_analysed(
    migrated_engine: Engine, committed_company: Company, settings: Settings
) -> None:
    cid = committed_company.id
    person = add_person(migrated_engine, cid, "Anouk", ANOUK)
    mid = add_mail(migrated_engine, cid, "De kraan lekt.", sender=ANOUK, person_id=person)
    assert on_demand.ensure_case(migrated_engine, settings, uuid4(), mid) is None
    with Session(migrated_engine) as s:
        assert s.scalar(select(UnderstandingRow.id).where(UnderstandingRow.message_id == mid)) is None


def _chat_only_whatsapp(engine: Engine, cid: UUID) -> tuple[UUID, UUID]:
    """(person, message) of a private WhatsApp chat the pipeline must never read (ADR 0015)."""
    person = add_person(engine, cid, "Anouk", ANOUK)
    mid = add_mail(engine, cid, "Privé bericht.", sender="+31611112222", person_id=person)
    with Session(engine) as s, s.begin():
        msg = s.get_one(MessageRow, mid)
        msg.channel, msg.pipeline_status = Channel.whatsapp, PipelineStatus.skipped
        s.add(ChannelIdentity(company_id=cid, person_id=person, channel=Channel.whatsapp, identity="+31611112222",
                              valid_from=date(2026, 1, 1)))  # fmt: skip
    return person, mid


def test_a_chats_only_message_is_never_analysed_linked_or_drafted(
    migrated_engine: Engine, committed_company: Company, settings: Settings, prompts: list[str]
) -> None:
    cid = committed_company.id
    person, mid = _chat_only_whatsapp(migrated_engine, cid)
    assert on_demand.ensure_case(migrated_engine, settings, cid, mid) is None
    body = contacts.EnhanceContactDraftRequest()
    with pytest.raises(HTTPException):
        contacts.enhance_whatsapp_draft(str(person), body, migrated_engine, settings, _principal(cid))
    with pytest.raises(HTTPException):
        contacts.enhance_email_draft(str(person), str(mid), body, migrated_engine, settings, _principal(cid))
    asked = contacts.GenerateDraftsRequest()
    assert (
        contacts.generate_whatsapp_drafts(str(person), asked, migrated_engine, settings, _principal(cid)).drafts == []
    )
    assert _generate(migrated_engine, settings, cid, person, mid).drafts == []
    with Session(migrated_engine) as s:
        assert list(s.scalars(select(ModelCall.id).where(ModelCall.company_id == cid))) == []
        assert s.scalar(select(UnderstandingRow.id).where(UnderstandingRow.message_id == mid)) is None
        assert s.scalar(select(CaseLink.id).where(CaseLink.message_id == mid)) is None
        assert s.get_one(MessageRow, mid).pipeline_status is PipelineStatus.skipped


def test_a_second_concurrent_link_opens_no_second_case(
    migrated_engine: Engine, committed_company: Company, settings: Settings
) -> None:
    cid = committed_company.id
    person = add_person(migrated_engine, cid, "Anouk", ANOUK)
    mid = add_mail(migrated_engine, cid, "De kraan lekt.", sender=ANOUK, person_id=person)
    _understood(migrated_engine, cid, mid)
    with Session(migrated_engine) as s:
        facts = link._load(s, mid)  # both racers read "no link yet"
    first = link._record(migrated_engine, facts, person, None, LinkMethod.new_case)
    second = link._record(migrated_engine, facts, person, None, LinkMethod.new_case)
    assert second.case_id == first.case_id
    with Session(migrated_engine) as s:
        assert len(list(s.scalars(select(Case.id).where(Case.company_id == cid)))) == 1


@pytest.mark.parametrize("suspicious", [False, True])
def test_no_lookups_are_planned_without_an_instruction_or_for_suspicious_mail(
    migrated_engine: Engine, committed_company: Company, settings: Settings, prompts: list[str],
    monkeypatch: pytest.MonkeyPatch, suspicious: bool,
) -> None:  # fmt: skip
    cid = committed_company.id
    _, case, mid = _case_mail(migrated_engine, cid)
    if suspicious:
        with Session(migrated_engine) as s, s.begin():
            row = s.scalars(select(UnderstandingRow).where(UnderstandingRow.message_id == mid)).one()
            row.body = {**row.body, "suspicious": {"flag": True, "reason": "x"}}
    planned: list[str] = []
    monkeypatch.setattr(enhance, "_plan_lookups", lambda *a: planned.append("x") or EnhancePlan())
    enhance_draft(
        migrated_engine, settings, cid, case, message_id=mid, instruction="vraag om een foto" if suspicious else ""
    )
    assert planned == []


def _reply_action(engine: Engine, cid: UUID, case: UUID, mid: UUID, body: str, status: ActionStatus) -> None:
    with Session(engine) as s, s.begin():
        s.add(ActionRow(company_id=cid, case_id=case, type=ActionType.reply_draft,
                        payload={"kind": "reply_draft", "channel": "gmail", "body_variants": [body]}, rationale="x",
                        context_ref=[mid], draft_version=1, status=status))  # fmt: skip


def test_contact_screen_offers_only_this_mails_waiting_draft(
    migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    person, case, old = _case_mail(migrated_engine, cid, days_ago=60)
    new = add_mail(migrated_engine, cid, "Nog een vraag.", sender=ANOUK, person_id=person, case_id=case)
    _reply_action(migrated_engine, cid, case, old, "Verworpen tekst.", ActionStatus.rejected)
    _reply_action(migrated_engine, cid, case, new, "Wacht op akkoord.", ActionStatus.pending_approval)
    shown = contacts.get_contact_communications(str(person), migrated_engine, _principal(cid), email=None, phone=None)
    drafts = {m.id: [d.body for d in m.draftVariants] for m in shown.emails}
    assert drafts[str(old)] == []
    assert drafts[str(new)] == ["Wacht op akkoord."]


def test_generate_drafts_on_our_own_sent_mail_drafts_nothing(
    migrated_engine: Engine, committed_company: Company, settings: Settings, prompts: list[str]
) -> None:
    cid = committed_company.id
    person, case, _ = _case_mail(migrated_engine, cid, days_ago=3)
    sent = add_mail(migrated_engine, cid, "Wij kijken.", sender=ANOUK, case_id=case, outbound_to=[ANOUK])
    assert _generate(migrated_engine, settings, cid, person, sent).drafts == []
    assert prompts == []


def test_a_failed_on_demand_read_leaves_held_mail_held(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    person = add_person(migrated_engine, cid, "Anouk", ANOUK)
    mid = add_mail(migrated_engine, cid, "De kraan lekt.", sender=ANOUK, person_id=person, history=True)
    with Session(migrated_engine) as s, s.begin():
        s.get_one(MessageRow, mid).pipeline_status = PipelineStatus.held

    def down(*_: Any, **__: Any) -> Any:
        raise AgentFailedError("model down")

    monkeypatch.setattr(understand, "run_agent", down)
    for _ in range(3):
        assert on_demand.ensure_case(migrated_engine, settings, cid, mid) is None
    with Session(migrated_engine) as s:
        msg = s.get_one(MessageRow, mid)
        assert (msg.pipeline_status, msg.pipeline_attempts or 0) == (PipelineStatus.held, 0)


def test_two_reads_at_once_write_one_understanding(
    migrated_engine: Engine, committed_company: Company, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = committed_company.id
    person = add_person(migrated_engine, cid, "Anouk", ANOUK)
    mid = add_mail(migrated_engine, cid, "De kraan lekt.", sender=ANOUK, person_id=person)
    both = Barrier(2, timeout=30)
    real = understand.run_agent

    def together(*args: Any, **kwargs: Any) -> Any:
        out = real(*args, **kwargs)
        both.wait()
        return out

    monkeypatch.setattr(understand, "run_agent", together)
    with ThreadPoolExecutor(2) as pool:
        ids = list(pool.map(lambda _: understand.understand_message(migrated_engine, settings, mid), range(2)))
    assert ids[0] == ids[1]
