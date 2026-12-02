"""QA bugs 9, 10, 11, 12 and 16 against real Postgres: what the tests of the first fixes did not prove.

9: a follow-up that carries its conversation id stays in that chat, in order. 10: a slower redraft cannot overwrite
the newer one. 11: the ask route reads units and people once, not once per case. 12: the SQL the prompt prescribes
gives the same number as the Inbox. 16: a Dutch question gets a Dutch breakdown with the right numbers.
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, select
from sqlalchemy.orm import Session

from app.api.inbox.routes import _build_live_threads
from app.api.v1.auth import Principal
from app.contracts import ActionType, Category, Channel, Direction, Urgency
from app.core.settings import Settings
from app.db.enums import ActionStatus, ApprovalStatus, LinkMethod, PersonKind
from app.db.models import (
    ActionRow,
    AgentConversation,
    Approval,
    Case,
    CaseLink,
    Company,
    Lease,
    LeaseParty,
    MessageRow,
    OwnerAccount,
    Person,
    RawEvent,
    UnderstandingRow,
    Unit,
)
from app.main import create_app
from app.pipeline import enhance, propose, redraft
from app.tools.query_agent.agent import format_answer
from app.tools.query_agent.executor import execute_readonly_query
from app.tools.query_agent.prompt import QUERY_AGENT_SYSTEM_PROMPT
from app.tools.query_agent.validator import validate_and_wrap_sql
from tests.api_auth import as_owner
from tests.integration.conftest import purge_company
from tests.integration.test_inbox_enhance_preview import _seed_pending_thread

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)


@contextmanager
def _owner_client(engine: Engine, settings: Settings) -> Iterator[tuple[TestClient, UUID]]:
    with Session(engine) as s, s.begin():
        company = Company(name="Astra QA", timezone="Europe/Amsterdam")
        s.add(company)
        s.flush()
        owner = OwnerAccount(
            company_id=company.id,
            display_name="Harjot Singh",
            whatsapp_e164=f"+3162{uuid4().int % 10**7:07d}",
            email=f"harjot-{uuid4().hex[:6]}@hr.test",
        )
        s.add(owner)
        s.flush()
        company_id, owner_id = company.id, owner.id
    principal = Principal(company_id=company_id, owner_id=owner_id, email="harjot@hr.test")
    try:
        with TestClient(as_owner(create_app(settings, engine=engine), principal)) as client:
            yield client, company_id
    finally:
        purge_company(engine, company_id)


# --- Bug 9: a second message lands in the same chat, with its context ---------------------------------------------


def test_bug_09_a_follow_up_that_carries_the_conversation_id_stays_in_that_chat_in_order(
    migrated_engine: Engine, test_settings: Settings
) -> None:
    with _owner_client(migrated_engine, test_settings) as (client, company_id):
        first = client.post("/api/agent/ask", json={"query": "hello"}).json()
        conv_id = first["conversation_id"]
        second = client.post("/api/agent/ask", json={"query": "thanks", "conversation_id": conv_id}).json()
        third = client.post("/api/agent/ask", json={"query": "hello", "conversation_id": conv_id}).json()
        assert second["conversation_id"] == third["conversation_id"] == conv_id

        detail = client.get(f"/api/agent/conversations/{conv_id}").json()
        assert [(t["sender"], t["text"][:6]) for t in detail["turns"]] == [
            ("user", "hello"),
            ("assistant", "Hi, I'"),
            ("user", "thanks"),
            ("assistant", "You're"),
            ("user", "hello"),
            ("assistant", "Hi, I'"),
        ]
        with Session(migrated_engine) as s:
            chats = s.scalar(
                select(func.count()).select_from(AgentConversation).where(AgentConversation.company_id == company_id)
            )
        assert chats == 1


def test_bug_09_a_follow_up_without_the_id_opens_a_second_chat_which_is_why_the_client_must_send_it(
    migrated_engine: Engine, test_settings: Settings
) -> None:
    """The original bug: the second send went out before the first returned its id. The server cannot join them."""
    with _owner_client(migrated_engine, test_settings) as (client, _company_id):
        a = client.post("/api/agent/ask", json={"query": "hello"}).json()["conversation_id"]
        b = client.post("/api/agent/ask", json={"query": "hello"}).json()["conversation_id"]
        assert a != b


# --- Bug 10: the slower request must not overwrite the newer draft ---------------------------------------------------


def _pending_approvals(engine: Engine, action_id: UUID) -> list[Approval]:
    with Session(engine) as s:
        rows = s.scalars(select(Approval).where(Approval.action_id == action_id).order_by(Approval.draft_version))
        return [a for a in rows if a.status is ApprovalStatus.pending]


def test_bug_10_a_slower_full_redraft_cannot_overwrite_the_newer_one(
    migrated_engine: Engine, test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Request A starts first and is slow; request B starts later and saves v2 while A is still thinking. A then finds
    the draft it was asked to improve gone: it saves nothing, and B's draft stays the one waiting."""
    company_id, case_id, action_id, first_approval = _seed_pending_thread(migrated_engine)
    settings = test_settings.model_copy(update={"llm_model": "fake"})
    real_guided = propose.guided_reply
    calls: list[str] = []
    inner: dict[str, enhance.EnhanceResult] = {}

    def slow_first(engine: Engine, cfg: Settings, loaded: Any) -> Any:
        calls.append("a" if not calls else "b")
        if calls == ["a"]:
            inner["b"] = enhance.enhance_draft(
                engine, cfg, company_id, case_id, instruction="Mention that the plumber comes on Monday morning"
            )
        return real_guided(engine, cfg, loaded)

    monkeypatch.setattr(propose, "guided_reply", slow_first)
    try:
        a = enhance.enhance_draft(
            migrated_engine, settings, company_id, case_id, instruction="Ask the tenant for photos of the leak"
        )
        assert inner["b"].ok is True
        assert inner["b"].draft_version == 2
        assert a.ok is False
        assert a.problem == redraft.NOT_LIVE

        with Session(migrated_engine) as s:
            action = s.get_one(ActionRow, action_id)
            first = s.get_one(Approval, first_approval)
        assert action.draft_version == 2  # only B's save; A added no version
        assert first.status is ApprovalStatus.expired
        waiting = _pending_approvals(migrated_engine, action_id)
        assert [(a_.draft_version, a_.id == inner["b"].approval_id) for a_ in waiting] == [(2, True)]
    finally:
        purge_company(migrated_engine, company_id)


def test_bug_10_a_slower_style_rewrite_cannot_overwrite_the_newer_one(
    migrated_engine: Engine, test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fast "make it shorter" path used to return None when it lost the race, and the caller then ran the heavy
    path and replaced the winner anyway."""
    company_id, case_id, action_id, _first = _seed_pending_thread(migrated_engine)
    settings = test_settings.model_copy(update={"llm_model": "fake"})
    real_run = enhance.run_agent
    seen: list[str] = []
    inner: dict[str, enhance.EnhanceResult] = {}
    text = "Original draft 1.\n\nBest regards,\nHarjot Singh"

    def slow_first(engine: Engine, cfg: Settings, spec: Any, prompt: Any, ctx: Any) -> Any:
        if spec.name == "enhance_style":
            seen.append("x")
            if len(seen) == 1:
                inner["b"] = enhance.enhance_draft(
                    engine, cfg, company_id, case_id, instruction="Firmer", current_text=text
                )
        return real_run(engine, cfg, spec, prompt, ctx)

    monkeypatch.setattr(enhance, "run_agent", slow_first)
    try:
        a = enhance.enhance_draft(
            migrated_engine, settings, company_id, case_id, instruction="Shorter", current_text=text
        )
        assert inner["b"].ok is True
        assert (a.ok, a.problem) == (False, redraft.NOT_LIVE)
        with Session(migrated_engine) as s:
            assert s.get_one(ActionRow, action_id).draft_version == 2
        assert [x.draft_version for x in _pending_approvals(migrated_engine, action_id)] == [2]
    finally:
        purge_company(migrated_engine, company_id)


# --- Bug 11: units and people are read once for all the open cases --------------------------------------------------


def _cases_with_units(engine: Engine, company_id: UUID, n: int) -> None:
    with Session(engine) as s, s.begin():
        for i in range(n):
            unit = Unit(company_id=company_id, label=f"U{i}", address=f"Teststraat {i}", valid_from=date(2026, 1, 1))
            person = Person(
                company_id=company_id, kind=PersonKind.tenant, display_name=f"Tenant {i}", valid_from=date(2026, 1, 1)
            )
            s.add_all([unit, person])
            s.flush()
            s.add(
                Case(
                    company_id=company_id,
                    unit_id=unit.id,
                    primary_person_id=person.id,
                    category=Category.maintenance,
                    urgency=Urgency.normal,
                    summary=f"Leak {i}",
                )
            )


def _lookups_while_asking(client: TestClient, engine: Engine) -> int:
    seen: list[str] = []

    def count(_conn: Any, _cur: Any, statement: str, *_a: Any) -> None:
        low = " ".join(statement.lower().split())
        if re.search(r"from (units|people) where (units|people)\.id = ", low):
            seen.append(low)

    event.listen(engine, "before_cursor_execute", count)
    try:
        res = client.post("/api/agent/ask", json={"query": "what is open right now"})
        assert res.status_code == 200, res.text
    finally:
        event.remove(engine, "before_cursor_execute", count)
    return len(seen)


def test_bug_11_the_ask_route_does_not_read_a_unit_and_a_person_per_open_case(
    migrated_engine: Engine, test_settings: Settings
) -> None:
    fake = test_settings.model_copy(update={"llm_model": "fake"})
    with _owner_client(migrated_engine, fake) as (client, company_id):
        _cases_with_units(migrated_engine, company_id, 2)
        few = _lookups_while_asking(client, migrated_engine)
        _cases_with_units(migrated_engine, company_id, 14)  # 16 open cases now
        many = _lookups_while_asking(client, migrated_engine)
        assert many <= few + 2, f"one read per case again: {few} reads for 2 cases, {many} for 16"


def test_bug_11_the_message_archive_is_scanned_once_for_two_questions_in_a_minute(
    migrated_engine: Engine, test_settings: Settings
) -> None:
    fake = test_settings.model_copy(update={"llm_model": "fake"})
    with _owner_client(migrated_engine, fake) as (client, _company_id):
        scans: list[str] = []

        def count(_conn: Any, _cur: Any, statement: str, *_a: Any) -> None:
            low = " ".join(statement.lower().split())
            if "count(messages.id)" in low and "group by messages.channel" in low:
                scans.append(low)

        event.listen(migrated_engine, "before_cursor_execute", count)
        try:
            for _ in range(2):
                assert client.post("/api/agent/ask", json={"query": "what is open right now"}).status_code == 200
        finally:
            event.remove(migrated_engine, "before_cursor_execute", count)
        assert len(scans) == 1


# --- Bug 12: the prompt's own SQL counts what the Inbox counts ------------------------------------------------------


def _draft_case(engine: Engine, company_id: UUID, *, kind: ActionType, snoozed: bool, closed: bool) -> None:
    with Session(engine) as s, s.begin():
        case = Case(
            company_id=company_id,
            category=Category.maintenance,
            urgency=Urgency.normal,
            summary="x",
            snoozed_until=NOW + timedelta(days=30) if snoozed else None,
        )
        if closed:
            from app.contracts import CaseState

            case.state = CaseState.closed
        s.add(case)
        raw = RawEvent(company_id=company_id, provider=Channel.gmail, provider_msg_id=f"raw-{uuid4()}", payload={})
        s.add(raw)
        s.flush()
        msg = MessageRow(
            company_id=company_id,
            raw_event_id=raw.id,
            channel=Channel.gmail,
            provider_msg_id=raw.provider_msg_id,
            thread_ref=f"thr-{uuid4()}",
            sender_identity="tenant@example.test",
            direction=Direction.inbound,
            sent_at=datetime.now(UTC) - timedelta(hours=1),
            text="Er is een lekkage.",
            meta={"subject": "Lekkage"},
        )
        s.add(msg)
        s.flush()
        s.add(CaseLink(company_id=company_id, case_id=case.id, message_id=msg.id, method=LinkMethod.thread))
        s.add(
            UnderstandingRow(
                company_id=company_id,
                message_id=msg.id,
                category=Category.maintenance,
                urgency=Urgency.normal,
                body={"requires_reply": True, "sender_role": "tenant"},
                prompt_version="understanding/v8",
            )
        )
        payload: dict[str, Any] = (
            {"kind": "reply_draft", "channel": "gmail", "subject": "Re: Lekkage", "body_variants": ["Dank u.", "Dag."]}
            if kind is ActionType.reply_draft
            else {"kind": "notify_owner", "text": "Notice"}
        )
        action = ActionRow(
            company_id=company_id,
            case_id=case.id,
            type=kind,
            payload=payload,
            rationale="r",
            context_ref=[msg.id],
            draft_version=1,
            status=ActionStatus.pending_approval,
        )
        s.add(action)
        s.flush()
        s.add(Approval(company_id=company_id, action_id=action.id, draft_version=1, status=ApprovalStatus.pending))


def _scalar(engine: Engine, company_id: UUID, sql: str) -> int:
    result = execute_readonly_query(engine, company_id, validate_and_wrap_sql(sql))
    assert result.ok, result.error
    return int(next(iter(result.rows[0].values())))


def test_bug_12_the_sql_the_prompt_prescribes_counts_the_inbox_needs_you_queue(
    migrated_engine: Engine, test_settings: Settings
) -> None:
    with Session(migrated_engine) as s, s.begin():
        company = Company(name="Approval count", timezone="Europe/Amsterdam")
        s.add(company)
        s.flush()
        company_id = company.id
    try:
        for _ in range(3):
            _draft_case(migrated_engine, company_id, kind=ActionType.reply_draft, snoozed=False, closed=False)
        _draft_case(migrated_engine, company_id, kind=ActionType.reply_draft, snoozed=True, closed=False)  # snoozed
        _draft_case(migrated_engine, company_id, kind=ActionType.reply_draft, snoozed=False, closed=True)  # done
        _draft_case(migrated_engine, company_id, kind=ActionType.notify_owner, snoozed=False, closed=False)  # no draft

        prescribed = re.search(
            r"`(SELECT count\(DISTINCT a\.case_id\) AS pending_drafts_count[^`]+)`", QUERY_AGENT_SYSTEM_PROMPT
        )
        assert prescribed is not None, "the prompt no longer prescribes a pending-drafts query"
        asked = _scalar(migrated_engine, company_id, prescribed.group(1))
        raw_pending = _scalar(
            migrated_engine, company_id, "SELECT count(*) AS n FROM v_approval_audit WHERE status = 'pending'"
        )
        with Session(migrated_engine) as s:
            threads = _build_live_threads(s, company_id, include_html=False)
        in_inbox = [
            t
            for t in threads
            if t["status"] == "needs_approval" and (t["gmailDrafts"] or t["whatsappDrafts"]) and not t["snoozedUntil"]
        ]

        assert asked == len(in_inbox) == 3
        assert raw_pending == 6, "the gap the owner saw: every pending approval, not the draft queue"
    finally:
        purge_company(migrated_engine, company_id)


# --- Bug 16: a Dutch question gets a Dutch breakdown, and the numbers are the Properties page's ---------------------


def test_bug_16_a_dutch_vacancy_question_gets_a_dutch_breakdown_with_the_in_force_lease_count(
    migrated_engine: Engine,
) -> None:
    with Session(migrated_engine) as s, s.begin():
        company = Company(name="Vacancy NL", timezone="Europe/Amsterdam")
        s.add(company)
        s.flush()
        company_id = company.id
        other = Company(name="Someone else", timezone="Europe/Amsterdam")  # another tenant's portfolio never counts
        s.add(other)
        s.flush()
        stranger = [
            Unit(company_id=other.id, label=f"X{i}", address=f"Elders {i}", valid_from=date(2020, 1, 1))
            for i in range(5)
        ]
        s.add_all(stranger)
        today = datetime.now(UTC).date()
        units = [
            Unit(company_id=company_id, label=f"U{i}", address=f"Dorpsstraat {i}", valid_from=date(2020, 1, 1))
            for i in range(4)
        ]
        s.add_all(units)
        s.flush()
        tenant = Person(company_id=company_id, kind=PersonKind.tenant, display_name="Jan", valid_from=date(2020, 1, 1))
        s.add(tenant)
        s.flush()
        # U0 occupied now; U1's lease starts next month (still vacant); U2's ended last month (vacant); U3 vacant.
        for unit, start, end in (
            (units[0], today - timedelta(days=200), None),
            (units[1], today + timedelta(days=30), None),
            (units[2], today - timedelta(days=400), today - timedelta(days=30)),
        ):
            lease = Lease(company_id=company_id, unit_id=unit.id, valid_from=start, valid_to=end)
            s.add(lease)
            s.flush()
            s.add(LeaseParty(company_id=company_id, lease_id=lease.id, person_id=tenant.id, role="tenant"))
    try:
        nl = format_answer(
            "Hoeveel panden staan er leeg?",
            [{"vacant_properties_count": 3}],
            1,
            engine=migrated_engine,
            company_id=company_id,
        )
        en = format_answer(
            "How many properties are vacant?",
            [{"vacant_properties_count": 3}],
            1,
            engine=migrated_engine,
            company_id=company_id,
        )
        assert "3 panden leeg" in nl
        assert "4 panden" in nl
        assert "1 verhuurde panden" in nl
        assert "vacant" not in nl.lower()
        assert "3 vacant properties" in en
        assert "4 total" in en
    finally:
        purge_company(migrated_engine, company_id)
