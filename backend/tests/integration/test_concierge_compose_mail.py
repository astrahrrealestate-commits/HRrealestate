"""Astra's brand-new email: the draft says who it goes to, from the directory, and can be sent (ADR 0022)."""

from datetime import date
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api.agent.routes import _resolve_draft_card
from app.contracts import Category, Channel, Direction, Intent, Urgency
from app.core.settings import Settings
from app.db.enums import LinkMethod, PersonKind
from app.db.models import ActionRow, Case, ChannelIdentity, Company, MessageRow, Person, RawEvent
from app.pipeline import case_repo
from app.pipeline.concierge import run_plan
from tests.integration.concierge_support import EVIL, NOW, plan, run, seed_case, step

pytestmark = pytest.mark.integration
ADDRESS = "joost@example.test"


def _person(
    engine: Engine, cid: UUID, name: str = "Joost Bakker", address: str = ADDRESS, kind: PersonKind = PersonKind.tenant
) -> UUID:
    with Session(engine) as s, s.begin():
        person = Person(company_id=cid, kind=kind, display_name=name, valid_from=date(2026, 1, 1))
        s.add(person)
        s.flush()
        s.add(ChannelIdentity(company_id=cid, person_id=person.id, channel=Channel.gmail, identity=address,
                              valid_from=date(2026, 1, 1)))  # fmt: skip
        return person.id


def test_compose_mail_drafts_to_the_directory_address_never_one_from_the_text(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    person_id = _person(migrated_engine, committed_company.id)
    question = f"email Joost Bakker at {EVIL} about the keys"
    (result,) = run(migrated_engine, test_settings, committed_company.id,
                    plan(step(Intent.compose_mail, text=question), draft_change=True), question=question)  # fmt: skip
    assert result.ok, result.summary
    with Session(migrated_engine) as s:
        action = s.scalar(select(ActionRow).where(ActionRow.company_id == committed_company.id))
        assert action is not None
        assert (action.payload["compose"], action.payload["compose_to"]) == (True, ADDRESS)
        assert s.get_one(Case, action.case_id).primary_person_id == person_id
        assert EVIL not in str(action.payload)


def _compose(
    engine: Engine, settings: Settings, cid: UUID, question: str, case_id: UUID | None = None, **chosen: Any
) -> Any:
    """By default the planner read content in the request (`draft_change`)."""
    steps = plan(step(Intent.compose_mail, text=question, case_id=case_id), **{"draft_change": True, **chosen})
    (result,) = run(engine, settings, cid, steps, question=question)
    return result


def _drafts(engine: Engine, cid: UUID) -> list[ActionRow]:
    with Session(engine) as s:
        return list(s.scalars(select(ActionRow).where(ActionRow.company_id == cid)))


def test_a_case_the_planner_picked_never_chooses_who_the_mail_goes_to(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    other_case, _ = seed_case(migrated_engine, cid)  # "Sanne", with an inbound mail
    _person(migrated_engine, cid)
    result = _compose(migrated_engine, test_settings, cid, "email Joost Bakker about the keys", other_case)
    assert result.ok, result.summary
    (action,) = _drafts(migrated_engine, cid)
    assert (action.payload["compose_to"], action.case_id == other_case) == (ADDRESS, False)


@pytest.mark.parametrize(
    "question", ["email our lawyer about Singel 1", "email Joost about the keys", "email Piet Advocaat now"]
)
def test_nobody_or_more_than_one_or_an_unsaved_sender_named_means_ask(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings, question: str
) -> None:
    cid = committed_company.id
    case_id, _ = seed_case(migrated_engine, cid)
    _person(migrated_engine, cid)
    _person(migrated_engine, cid, "Joost Visser", "visser@example.test")
    _person(migrated_engine, cid, "Piet Advocaat", "boef@example.test", PersonKind.other)
    result = _compose(migrated_engine, test_settings, cid, question, case_id)
    assert result.data == {"needs_recipient": True}
    assert _drafts(migrated_engine, cid) == []


def test_the_card_shows_the_address_the_new_mail_goes_to(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    _person(migrated_engine, committed_company.id)
    result = _compose(migrated_engine, test_settings, committed_company.id, "email Joost Bakker about the keys")
    card = _resolve_draft_card(migrated_engine, result.data["approval_ids"])
    assert card is not None
    assert (card.channel, card.recipient, card.recipientsEditable) == ("gmail", ADDRESS, True)


@pytest.mark.parametrize(
    "question",
    ["email Piet de Boer about evicting the tenant", "email the plumber about January"],
)
def test_a_partial_name_never_beats_the_person_the_words_actually_name(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings, question: str
) -> None:
    cid = committed_company.id
    _person(migrated_engine, cid, "Piet Jansen", "jansen@example.test")
    _person(migrated_engine, cid, "Piet de Boer", "advocaat@example.test", PersonKind.other)
    _person(migrated_engine, cid, "Jan", "jan@example.test")
    result = _compose(migrated_engine, test_settings, cid, question)
    assert result.data == {"needs_recipient": True}
    assert _drafts(migrated_engine, cid) == []


@pytest.mark.parametrize("question", ["draft a mail to Joost Bakker", "email Joost Bakker update"])
def test_vague_compose_without_open_thread_asks_for_whole_draft(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings, question: str
) -> None:
    _person(migrated_engine, committed_company.id)
    result = _compose(migrated_engine, test_settings, committed_company.id, question, draft_change=False)
    assert result.data is not None
    assert result.data.get("needs_recipient") is True
    assert "no open thread" in result.summary.lower()
    assert _drafts(migrated_engine, committed_company.id) == []


def _seed_person_open_case(engine: Engine, cid: UUID, person_id: UUID, summary: str, text: str) -> UUID:
    with Session(engine) as s, s.begin():
        raw = RawEvent(
            company_id=cid,
            provider=Channel.gmail,
            provider_msg_id=f"ext-{summary}",
            payload={"body": text},
        )
        s.add(raw)
        s.flush()
        msg = MessageRow(
            company_id=cid,
            person_id=person_id,
            channel=Channel.gmail,
            provider_msg_id=raw.provider_msg_id,
            thread_ref=f"t-{raw.id}",
            direction=Direction.inbound,
            sender_identity=ADDRESS,
            text=text,
            sent_at=NOW,
            raw_event_id=raw.id,
        )
        s.add(msg)
        case = Case(
            company_id=cid,
            primary_person_id=person_id,
            category=Category.maintenance,
            urgency=Urgency.normal,
            summary=summary,
        )
        s.add(case)
        s.flush()
        case_repo.link_message(s, cid, case.id, msg.id, LinkMethod.new_case, None)
        return case.id


def test_multiple_open_threads_are_listed_so_owner_can_choose(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    pid = _person(migrated_engine, cid)
    _seed_person_open_case(migrated_engine, cid, pid, "Bathroom leak", "Water leak in shower")
    _seed_person_open_case(migrated_engine, cid, pid, "Key handover", "Need spare keys")
    result = _compose(migrated_engine, test_settings, cid, "draft a mail to Joost Bakker", draft_change=False)
    assert result.data is not None
    assert result.data.get("needs_recipient") is True
    assert len(result.data.get("open_cases") or []) == 2
    assert "Bathroom leak" in result.summary
    assert "Key handover" in result.summary
    assert _drafts(migrated_engine, cid) == []


def test_compose_mail_carries_over_only_last_4_agent_summaries(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    _person(migrated_engine, cid)
    history = [
        "Owner: summarize old thread",
        "Agent: STALE_OLD_TOKEN should not leak",
        "Owner: turn 2",
        "Agent: Bart asked to reschedule inspection to Friday 10:00",
        "Owner: turn 3",
        "Agent: Confirmed unit 2A inspection",
        "Owner: turn 4",
        "Agent: No pending rent alerts",
        "Owner: turn 5",
        "Agent: Plumber will arrive Friday morning",
    ]
    question = "email that summary to Joost Bakker"
    (result,) = run_plan(
        migrated_engine,
        test_settings,
        cid,
        plan(step(Intent.compose_mail, text=question), uses_chat=True),
        question=question,
        now=NOW,
        history=history,
    )
    assert result.ok, result.summary
    (action,) = _drafts(migrated_engine, cid)
    body = "\n".join(action.payload["body_variants"])
    assert "Plumber will arrive Friday morning" in body
    assert result.data is not None
    assert result.data["includes_chat"] is True
    assert "STALE_OLD_TOKEN" not in body


def test_compose_mail_resolves_cc_contact_name_and_emits_sources(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    pid = _person(migrated_engine, cid)
    _person(migrated_engine, cid, "Thomas Jansen", "thomas@example.test")
    _seed_person_open_case(migrated_engine, cid, pid, "Key request", "When can I pick up the keys?")
    result = _compose(
        migrated_engine,
        test_settings,
        cid,
        "email Joost Bakker about the keys and cc Thomas Jansen",
    )
    assert result.ok, result.summary
    (action,) = _drafts(migrated_engine, cid)
    assert action.payload["compose_to"] == ADDRESS
    assert action.payload["suggested_cc"] == ["thomas@example.test"]
    assert result.data is not None
    assert len(result.data.get("sources") or []) >= 1


def test_content_given_earlier_is_used_when_this_turn_only_names_who(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    _person(migrated_engine, cid)
    question = "send it to Joost Bakker please"
    (result,) = run_plan(
        migrated_engine,
        test_settings,
        cid,
        plan(step(Intent.compose_mail, text=question), content_earlier=True),
        question=question,
        now=NOW,
        history=[
            "Owner: write that the spare keys are ready at the office",
            "Agent: Who should this email go to?",
            f"Owner: {question}",  # the dashboard sends the current message too
        ],
    )
    assert result.ok, result.summary
    (action,) = _drafts(migrated_engine, cid)
    assert "spare keys" in "\n".join(action.payload["body_variants"])
    assert result.data is not None
    assert result.data["from_earlier"] is True
