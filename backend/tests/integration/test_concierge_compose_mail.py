"""Astra's brand-new email: the draft says who it goes to, from the directory, and can be sent (ADR 0022)."""

from datetime import date
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api.agent.routes import _resolve_draft_card
from app.contracts import Channel, Intent
from app.core.settings import Settings
from app.db.enums import PersonKind
from app.db.models import ActionRow, Case, ChannelIdentity, Company, Person
from tests.integration.concierge_support import EVIL, plan, run, seed_case, step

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
                    plan(step(Intent.compose_mail, text=question)), question=question)  # fmt: skip
    assert result.ok, result.summary
    with Session(migrated_engine) as s:
        action = s.scalar(select(ActionRow).where(ActionRow.company_id == committed_company.id))
        assert action is not None
        assert (action.payload["compose"], action.payload["compose_to"]) == (True, ADDRESS)
        assert s.get_one(Case, action.case_id).primary_person_id == person_id
        assert EVIL not in str(action.payload)


def _compose(engine: Engine, settings: Settings, cid: UUID, question: str, case_id: UUID | None = None) -> Any:
    steps = plan(step(Intent.compose_mail, text=question, case_id=case_id))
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
