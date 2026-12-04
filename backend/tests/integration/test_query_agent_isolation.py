"""Two-company Postgres isolation tests for the Custom Query Agent views, base tables, and enhance caller."""

from collections.abc import Iterator
from datetime import UTC, datetime
from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.contracts import Category, Channel, Direction, Urgency
from app.core.settings import Settings
from app.db.enums import PipelineStatus, TaskStatus, WaitStatus
from app.db.models import (
    CalendarEventRow,
    Case,
    Company,
    Lease,
    LeaseParty,
    MessageRow,
    Person,
    RawEvent,
    TaskRow,
    Unit,
    WaitRow,
)
from app.pipeline.enhance import _extra_db
from app.tools.query_agent.agent import SQLQueryProposal
from app.tools.query_agent.allowlist import ALLOWED_BASE_TABLES, ALLOWED_VIEWS
from app.tools.query_agent.executor import execute_readonly_query
from tests.integration.conftest import purge_company

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)


@pytest.fixture
def two_companies(migrated_engine: Engine, committed_company: Company) -> Iterator[tuple[UUID, UUID]]:
    """Seed distinct domain records for Company A (`mine`) and Company B (`theirs`)."""
    mine = committed_company.id
    with Session(migrated_engine, expire_on_commit=False) as s:
        other = Company(name="Foreign BV")
        s.add(other)
        s.flush()
        theirs = other.id

        for cid, label in ((mine, "Alpha"), (theirs, "SecretForeign")):
            unit = Unit(company_id=cid, label=f"{label}-U1", address=f"{label}straat 1", valid_from=NOW.date())
            person = Person(company_id=cid, kind="tenant", display_name=f"{label} Tenant", valid_from=NOW.date())
            raw = RawEvent(
                company_id=cid,
                provider=Channel.gmail,
                provider_msg_id=f"{label}-msg-1",
                payload={"subject": f"{label} subject"},
            )
            s.add_all([unit, person, raw])
            s.flush()

            lease = Lease(company_id=cid, unit_id=unit.id, valid_from=NOW.date())
            case = Case(
                company_id=cid,
                unit_id=unit.id,
                primary_person_id=person.id,
                category=Category.maintenance,
                urgency=Urgency.normal,
                summary=f"{label} leak",
            )
            s.add_all([lease, case])
            s.flush()

            s.add(LeaseParty(company_id=cid, lease_id=lease.id, person_id=person.id, role="tenant"))
            s.add(
                TaskRow(
                    company_id=cid,
                    case_id=case.id,
                    title=f"{label} task",
                    assignee="owner",
                    source="owner",
                    status=TaskStatus.open,
                )
            )
            s.add(
                CalendarEventRow(
                    company_id=cid,
                    case_id=case.id,
                    title=f"{label} visit",
                    location=f"{label}straat 1",
                    start_time=NOW,
                    end_time=NOW,
                    status="confirmed",
                    event_type="inspection",
                )
            )
            s.add(
                MessageRow(
                    company_id=cid,
                    raw_event_id=raw.id,
                    channel=Channel.gmail,
                    provider_msg_id=f"{label}-msg-1",
                    sender_identity=f"{label.lower()}@example.com",
                    direction=Direction.inbound,
                    sent_at=NOW,
                    person_id=person.id,
                    text=f"{label} message",
                    pipeline_status=PipelineStatus.done,
                )
            )
            s.add(
                WaitRow(
                    company_id=cid,
                    case_id=case.id,
                    party_person_id=person.id,
                    about=f"{label} wait",
                    status=WaitStatus.waiting,
                    expected_by=NOW,
                )
            )
        s.commit()

    yield mine, theirs
    purge_company(migrated_engine, theirs)


def test_every_allowlisted_view_isolates_companies_as_estateos_readonly(
    migrated_engine: Engine, two_companies: tuple[UUID, UUID]
) -> None:
    mine, _theirs = two_companies
    for view in sorted(ALLOWED_VIEWS):
        res = execute_readonly_query(migrated_engine, mine, f"SELECT * FROM {view} LIMIT 50")  # noqa: S608
        assert res.ok is True, f"View {view} failed: {res.error}"
        for row in res.rows:
            if "company_id" in row and row["company_id"] is not None:
                assert UUID(str(row["company_id"])) == mine, f"{view} leaked another company's row"

    # Explicitly confirm Company A sees its own rows in 0023 views and never sees Company B's seeded rows
    for view in ("v_active_leases", "v_case_overview", "v_task_overview", "v_scheduled_visits", "v_message_stats"):
        res = execute_readonly_query(migrated_engine, mine, f"SELECT * FROM {view} LIMIT 50")  # noqa: S608
        assert res.ok is True
        assert res.row_count >= 1
        serialized = str(res.rows)
        assert "SecretForeign" not in serialized


def test_every_allowlisted_base_table_enforces_rls_for_estateos_readonly(
    migrated_engine: Engine, two_companies: tuple[UUID, UUID]
) -> None:
    mine, theirs = two_companies
    for table in sorted(ALLOWED_BASE_TABLES):
        res = execute_readonly_query(
            migrated_engine,
            mine,
            f"SELECT * FROM {table} WHERE company_id = '{theirs}' LIMIT 50",  # noqa: S608
        )
        assert res.ok is True, f"Base table {table} failed: {res.error}"
        assert res.rows == [], f"Base table {table} leaked foreign company rows!"


def test_estateos_readonly_fails_closed_when_company_setting_missing(
    migrated_engine: Engine, two_companies: tuple[UUID, UUID]
) -> None:
    with Session(migrated_engine) as s:
        s.execute(text("SET LOCAL ROLE estateos_readonly;"))
        assert s.scalar(text("SELECT count(*) FROM cases")) == 0
        assert s.scalar(text("SELECT count(*) FROM v_case_overview")) == 0


def test_enhance_extra_db_caller_respects_company_rls(
    migrated_engine: Engine, test_settings: Settings, two_companies: tuple[UUID, UUID]
) -> None:
    mine, _theirs = two_companies
    proposal = SQLQueryProposal(sql="SELECT summary FROM cases LIMIT 50", rationale="inspect cases")
    with patch("app.tools.query_agent.agent.propose_sql", return_value=proposal):
        answer, source = _extra_db(migrated_engine, test_settings, mine, "Show case summaries")
    assert source == "Portfolio DB"
    assert answer is not None
    assert "Alpha leak" in answer
    assert "SecretForeign" not in answer
