"""The owner named a property or a person: Astra acts only on a case that is about it (QA Q103, Q106, Q248)."""

from datetime import date
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.contracts import Intent
from app.core.settings import Settings
from app.db.models import ActionRow, Case, Company, Unit
from app.pipeline.concierge_base import StepResult
from tests.integration.concierge_support import plan, run, seed_case, step

pytestmark = pytest.mark.integration
HERE, THERE = "Adriaen Blockstraat 58", "Prinses Marijkestraat 4A"


@pytest.fixture
def engine(migrated_engine: Engine) -> Engine:
    return migrated_engine


@pytest.fixture
def cid(committed_company: Company) -> UUID:
    return committed_company.id


def _case_at(engine: Engine, cid: UUID, address: str, text: str = "Er lekt water") -> UUID:
    case_id, _ = seed_case(engine, cid, text)
    with Session(engine) as s, s.begin():
        unit = Unit(company_id=cid, label=address, address=address, valid_from=date(2026, 1, 1))
        s.add(unit)
        s.flush()
        s.get_one(Case, case_id).unit_id = unit.id
    return case_id


def _draft(engine: Engine, settings: Settings, cid: UUID, case_id: UUID, **named: Any) -> StepResult:
    chosen = step(Intent.draft_reply, case_id=case_id).model_copy(update=named)
    (result,) = run(engine, settings, cid, plan(chosen))
    return result


def _drafts(engine: Engine, cid: UUID) -> int:
    with Session(engine) as s:
        return len(list(s.scalars(select(ActionRow.id).where(ActionRow.company_id == cid))))


def test_a_case_at_another_property_is_not_drafted_and_the_right_one_is_offered(
    engine: Engine, test_settings: Settings, cid: UUID
) -> None:
    _case_at(engine, cid, HERE)
    wrong = _case_at(engine, cid, THERE)
    result = _draft(engine, test_settings, cid, wrong, place=HERE)
    assert result.ok is False
    assert HERE in result.summary
    assert "Sanne" in result.summary
    assert _drafts(engine, cid) == 0


def test_a_case_at_the_named_property_is_drafted(engine: Engine, test_settings: Settings, cid: UUID) -> None:
    case_id = _case_at(engine, cid, HERE)
    assert _draft(engine, test_settings, cid, case_id, place=HERE).ok


def test_a_property_that_is_not_on_file_drafts_nothing(engine: Engine, test_settings: Settings, cid: UUID) -> None:
    case_id = _case_at(engine, cid, HERE)
    result = _draft(engine, test_settings, cid, case_id, place="Singel 400")
    assert "Singel 400" in result.summary
    assert _drafts(engine, cid) == 0


def test_another_persons_case_is_not_drafted(engine: Engine, test_settings: Settings, cid: UUID) -> None:
    case_id = _case_at(engine, cid, HERE)
    assert _draft(engine, test_settings, cid, case_id, person="Pieter Bakker").ok is False
    assert _draft(engine, test_settings, cid, case_id, person="Sanne").ok


def test_an_address_the_case_never_mentions_drafts_nothing(engine: Engine, test_settings: Settings, cid: UUID) -> None:
    other = _case_at(engine, cid, THERE)
    bounced = _case_at(engine, cid, HERE, "Delivery failed for kanak.c@seedicon.com")
    assert _draft(engine, test_settings, cid, other, person="kanak.c@seedicon.com").ok is False
    assert _draft(engine, test_settings, cid, bounced, person="kanak.c@seedicon.com").ok
