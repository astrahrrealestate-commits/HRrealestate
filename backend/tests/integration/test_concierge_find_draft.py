"""'Show me that draft': Astra finds a waiting draft by person, case ref or "the one I just made" (QA Q101, Q105,
Q108)."""

from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.contracts import Intent
from app.core.ids import case_ref
from app.core.settings import Settings
from app.db.models import Approval, Company, Person
from app.pipeline.concierge_base import StepResult
from tests.integration.concierge_support import NOW, plan, run, seed_case, step

pytestmark = pytest.mark.integration


@pytest.fixture
def engine(migrated_engine: Engine) -> Engine:
    return migrated_engine


@pytest.fixture
def cid(committed_company: Company) -> UUID:
    return committed_company.id


def _drafted(engine: Engine, settings: Settings, cid: UUID, name: str, text: str) -> tuple[UUID, str]:
    case_id, tenant = seed_case(engine, cid, text)
    with Session(engine) as s, s.begin():
        s.get_one(Person, tenant).display_name = name
    (made,) = run(engine, settings, cid, plan(step(Intent.draft_reply, case_id=case_id)))
    assert made.ok, made.summary
    return case_id, made.data["approval_ids"][0]  # type: ignore[index]


def _show(engine: Engine, settings: Settings, cid: UUID, **chosen: Any) -> StepResult:
    (shown,) = run(engine, settings, cid, plan(step(Intent.show_drafts).model_copy(update=chosen)))
    return shown


def _ids(result: StepResult) -> list[str]:
    return list((result.data or {}).get("approval_ids") or [])


def test_a_draft_is_found_by_the_person_named(engine: Engine, test_settings: Settings, cid: UUID) -> None:
    _, mine = _drafted(engine, test_settings, cid, "Sanne de Vries", "Er lekt water")
    _drafted(engine, test_settings, cid, "Pieter Bakker", "De sleutel past niet")
    assert _ids(_show(engine, test_settings, cid, person="Sanne de Vries")) == [mine]


def test_a_draft_is_found_by_the_case_ref(engine: Engine, test_settings: Settings, cid: UUID) -> None:
    case_id, mine = _drafted(engine, test_settings, cid, "Sanne de Vries", "Er lekt water")
    _drafted(engine, test_settings, cid, "Pieter Bakker", "De sleutel past niet")
    assert _ids(_show(engine, test_settings, cid, task_ref=case_ref(case_id))) == [mine]


def test_the_one_just_made_is_the_newest(engine: Engine, test_settings: Settings, cid: UUID) -> None:
    _, older = _drafted(engine, test_settings, cid, "Sanne de Vries", "Er lekt water")
    _, newer = _drafted(engine, test_settings, cid, "Pieter Bakker", "De sleutel past niet")
    with Session(engine) as s, s.begin():
        s.execute(update(Approval).where(Approval.id == UUID(older)).values(created_at=NOW.replace(year=2025)))
    assert _ids(_show(engine, test_settings, cid, pick="latest")) == [newer]


def test_several_waiting_drafts_are_listed_to_choose_from(engine: Engine, test_settings: Settings, cid: UUID) -> None:
    _drafted(engine, test_settings, cid, "Sanne de Vries", "Er lekt water")
    _drafted(engine, test_settings, cid, "Pieter Bakker", "De sleutel past niet")
    shown = _show(engine, test_settings, cid)
    assert _ids(shown) == []
    assert "Sanne de Vries" in shown.summary
    assert "Pieter Bakker" in shown.summary


def test_no_waiting_draft_is_said_plainly_and_nothing_is_drafted(
    engine: Engine, test_settings: Settings, cid: UUID
) -> None:
    seed_case(engine, cid, "Er lekt water")
    shown = _show(engine, test_settings, cid, person="Sanne")
    assert "no draft" in shown.summary.lower()
    with Session(engine) as s:
        assert list(s.scalars(select(Approval.id).where(Approval.company_id == cid))) == []
