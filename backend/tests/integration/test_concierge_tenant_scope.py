"""Another company's rows never reach a chained step, a draft lookup or a name check (ADR 0027, security audit)."""

from datetime import date
from uuid import UUID

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.contracts import Intent
from app.core.settings import Settings
from app.db.models import Company, Person, Unit
from app.pipeline import concierge_handover, named_records
from app.pipeline.concierge_base import StepResult
from tests.integration.concierge_support import plan, run, seed_case, step
from tests.integration.conftest import purge_company

pytestmark = pytest.mark.integration


@pytest.fixture
def engine(migrated_engine: Engine) -> Engine:
    return migrated_engine


@pytest.fixture
def mine(committed_company: Company) -> UUID:
    return committed_company.id


@pytest.fixture
def theirs(migrated_engine: Engine) -> UUID:
    with Session(migrated_engine, expire_on_commit=False) as s:
        other = Company(name="Other BV")
        s.add(other)
        s.commit()
    yield other.id
    purge_company(migrated_engine, other.id)


def test_a_foreign_case_in_an_earlier_result_is_not_handed_on(engine: Engine, mine: UUID, theirs: UUID) -> None:
    foreign, _ = seed_case(engine, theirs, "boilerstoring")
    result = StepResult(
        Intent.search_inbox, True, "found", {"case_id": str(foreign), "rows": [{"case_id": str(foreign)}]}, None
    )
    with Session(engine) as s:
        assert concierge_handover.produced_cases(s, mine, result) == []


def test_a_foreign_pending_draft_is_never_listed(
    engine: Engine, test_settings: Settings, mine: UUID, theirs: UUID
) -> None:
    foreign, _ = seed_case(engine, theirs, "Er lekt water")
    (made,) = run(engine, test_settings, theirs, plan(step(Intent.draft_reply, case_id=foreign)))
    assert made.ok, made.summary
    (shown,) = run(engine, test_settings, mine, plan(step(Intent.show_drafts)))
    assert shown.data is None
    assert "no draft" in shown.summary.lower()


def test_a_foreign_unit_or_person_never_matches_a_name(engine: Engine, mine: UUID, theirs: UUID) -> None:
    with Session(engine) as s, s.begin():
        s.add(Unit(company_id=theirs, label="Grutto 53", address="Grutto 53 Bodegraven", valid_from=date(2026, 1, 1)))
        s.add(
            Person(
                company_id=theirs,
                kind="contractor",
                display_name="Jan de Vries",
                trade="loodgieter",
                valid_from=date(2026, 1, 1),
            )
        )
    with Session(engine) as s:
        assert named_records.units_matching(s, mine, "Grutto 53") == []
        assert named_records.people_named(s, mine, "Jan de Vries") == []
        assert named_records.people_of_trade(s, mine, "loodgieter") == []
