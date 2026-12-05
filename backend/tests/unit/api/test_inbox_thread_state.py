"""Unit tests for Inbox thread state endpoints (/read, /done, /snooze) and validation."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.inbox.routes import (
    CreateGmailDraftRequest,
    ThreadReadRequest,
    ThreadReplyRequest,
    ThreadSnoozeRequest,
    create_gmail_draft,
    mark_thread_done,
    mark_thread_read,
    reopen_thread,
    send_thread_reply,
    snooze_thread,
)
from app.api.v1.auth import Principal
from app.api.v1.sections import Access
from app.db.models.pipeline import CaseState
from app.pipeline.case_done import Reopened

PRINCIPAL = Principal(company_id=uuid4(), owner_id=uuid4(), email="owner@example.test")


def _mock_session_with_case(case_obj: object | None) -> MagicMock:
    session = MagicMock()
    session.scalar.return_value = case_obj
    session.__enter__ = MagicMock(return_value=session)
    session.__exit__ = MagicMock(return_value=False)
    session.begin.return_value.__enter__ = MagicMock(return_value=None)
    session.begin.return_value.__exit__ = MagicMock(return_value=False)
    return session


def test_mark_thread_read_and_unread() -> None:
    case_uuid = uuid4()
    case_obj = SimpleNamespace(id=case_uuid, company_id=PRINCIPAL.company_id, last_read_at=None)
    session = _mock_session_with_case(case_obj)

    with patch("app.api.inbox.routes.Session", return_value=session):
        res_read = mark_thread_read(
            f"case-{case_uuid}",
            engine=MagicMock(),
            principal=PRINCIPAL,
            req=ThreadReadRequest(read=True),
        )
        assert res_read == {"ok": True, "caseId": str(case_uuid), "isRead": True}
        assert case_obj.last_read_at is not None

        res_unread = mark_thread_read(
            str(case_uuid),
            engine=MagicMock(),
            principal=PRINCIPAL,
            req=ThreadReadRequest(read=False),
        )
        assert res_unread == {"ok": True, "caseId": str(case_uuid), "isRead": False}
        assert case_obj.last_read_at is None


def test_mark_thread_done_closes_case_and_records_event() -> None:
    case_uuid = uuid4()
    case_obj = SimpleNamespace(
        id=case_uuid,
        company_id=PRINCIPAL.company_id,
        state=CaseState.open,
        resolved_at=None,
        last_read_at=None,
        snoozed_until=datetime(2026, 12, 1, tzinfo=UTC),
    )
    session = _mock_session_with_case(case_obj)

    with patch("app.api.inbox.routes.Session", return_value=session):
        res = mark_thread_done(f"case-{case_uuid}", engine=MagicMock(), principal=PRINCIPAL)

    assert res == {"ok": True, "caseId": str(case_uuid), "status": "closed"}
    assert case_obj.state is CaseState.closed
    assert case_obj.resolved_at is not None
    assert case_obj.last_read_at is not None
    assert case_obj.snoozed_until is None
    assert session.add.called


def test_reopen_thread_returns_the_restored_state_and_404s_on_a_missing_case() -> None:
    case_uuid = uuid4()
    case_obj = SimpleNamespace(id=case_uuid, company_id=PRINCIPAL.company_id, state=CaseState.closed)
    session = _mock_session_with_case(case_obj)

    with (
        patch("app.api.inbox.routes.Session", return_value=session),
        patch(
            "app.api.inbox.routes.case_done.reopen", return_value=Reopened(CaseState.waiting_on_owner, False)
        ) as reopen,
    ):
        res = reopen_thread(f"case-{case_uuid}", engine=MagicMock(), principal=PRINCIPAL)
    assert res == {"ok": True, "caseId": str(case_uuid), "status": "waiting_on_owner", "draftsRestored": False}
    reopen.assert_called_once()

    with (
        patch("app.api.inbox.routes.Session", return_value=_mock_session_with_case(None)),
        pytest.raises(HTTPException) as missing,
    ):
        reopen_thread(str(uuid4()), engine=MagicMock(), principal=PRINCIPAL)
    assert missing.value.status_code == 404


def test_snooze_thread_persists_timestamp_and_rejects_bad_iso() -> None:
    case_uuid = uuid4()
    case_obj = SimpleNamespace(
        id=case_uuid,
        company_id=PRINCIPAL.company_id,
        snoozed_until=None,
        last_read_at=None,
    )
    session = _mock_session_with_case(case_obj)

    with patch("app.api.inbox.routes.Session", return_value=session):
        with pytest.raises(HTTPException) as bad_exc:
            snooze_thread(
                str(case_uuid),
                engine=MagicMock(),
                principal=PRINCIPAL,
                req=ThreadSnoozeRequest(until="not-a-date"),
            )
        assert bad_exc.value.status_code == 422

        res = snooze_thread(
            f"case-{case_uuid}",
            engine=MagicMock(),
            principal=PRINCIPAL,
            req=ThreadSnoozeRequest(until="2026-12-01T08:00:00+00:00"),
        )
        assert res["ok"] is True
        assert res["caseId"] == str(case_uuid)
        assert res["snoozedUntil"].startswith("2026-12-01T08:00:00")
        assert case_obj.snoozed_until == datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
        assert case_obj.last_read_at is not None


def test_thread_state_returns_404_when_case_missing_and_400_on_bad_id() -> None:
    session = _mock_session_with_case(None)
    with patch("app.api.inbox.routes.Session", return_value=session):
        with pytest.raises(HTTPException) as bad_id:
            mark_thread_done("not-a-uuid", engine=MagicMock(), principal=PRINCIPAL)
        assert bad_id.value.status_code == 400

        for fn in (
            lambda: mark_thread_done(str(uuid4()), engine=MagicMock(), principal=PRINCIPAL),
            lambda: mark_thread_read(
                str(uuid4()), engine=MagicMock(), principal=PRINCIPAL, req=ThreadReadRequest(read=True)
            ),
            lambda: snooze_thread(str(uuid4()), engine=MagicMock(), principal=PRINCIPAL, req=ThreadSnoozeRequest()),
        ):
            with pytest.raises(HTTPException) as not_found:
                fn()
            assert not_found.value.status_code == 404


def test_create_gmail_draft_opens_thread_when_thread_id_present_and_compose_otherwise() -> None:
    session = _mock_session_with_case(None)
    session.scalars.return_value.first.return_value = None
    with patch("app.api.inbox.routes.Session", return_value=session):
        threaded = create_gmail_draft(
            CreateGmailDraftRequest(
                to_email="lawyer@example.nl",
                subject="Notice",
                body="Reply text",
                thread_id="19abc123",
            ),
            engine=MagicMock(),
            principal=PRINCIPAL,
        )
        assert threaded["ok"] is True
        assert threaded["threaded"] is True
        assert threaded["web_url"] == "https://mail.google.com/mail/#all/19abc123"

        fresh = create_gmail_draft(
            CreateGmailDraftRequest(
                to_email="lawyer@example.nl",
                subject="New inquiry",
                body="Hello",
            ),
            engine=MagicMock(),
            principal=PRINCIPAL,
        )
        assert fresh["ok"] is True
        assert fresh["threaded"] is False
        assert fresh["web_url"].startswith("https://mail.google.com/mail/?view=cm")


def test_send_thread_reply_creates_approved_action_and_enqueues_sender() -> None:
    case_uuid = uuid4()
    msg_uuid = uuid4()
    case_obj = SimpleNamespace(
        id=case_uuid,
        company_id=PRINCIPAL.company_id,
        state=CaseState.open,
        summary="Open inquiry",
        summary_version=1,
    )
    msg_obj = SimpleNamespace(id=msg_uuid, channel="gmail")
    session = _mock_session_with_case(None)
    session.scalar.side_effect = [case_obj, msg_obj]
    session.get.return_value = SimpleNamespace(id=PRINCIPAL.company_id, paused=False)
    added_rows: list[object] = []

    def _add(obj: object) -> None:
        if getattr(obj, "id", None) is None and hasattr(obj, "payload"):
            obj.id = uuid4()  # type: ignore[attr-defined]
        added_rows.append(obj)

    session.add.side_effect = _add
    wf_client = MagicMock()

    with (
        patch("app.api.inbox.routes.Session", return_value=session),
        patch("app.api.inbox.routes.enqueue.enqueue_execute") as mock_enqueue,
    ):
        res = send_thread_reply(
            f"case-{case_uuid}",
            ThreadReplyRequest(body="  Thank you, we will inspect this week.  ", channel="gmail"),
            engine=MagicMock(),
            client=wf_client,
            principal=PRINCIPAL,
        )

    assert res["status"] == "approved"
    assert res["decision"] == "execute"
    mock_enqueue.assert_called_once()
    assert len(added_rows) >= 3


def test_get_inbox_threads_passes_sort_priority_param() -> None:
    from app.api.inbox.listing import ThreadPage
    from app.api.inbox.routes import get_inbox_threads

    session = _mock_session_with_case(None)
    with (
        patch("app.api.inbox.routes.Session", return_value=session),
        patch("app.api.inbox.routes.list_threads", return_value=ThreadPage([], 0, False)) as mock_list,
    ):
        get_inbox_threads(engine=MagicMock(), sort="priority", limit=100, principal=PRINCIPAL)
    mock_list.assert_called_once()
    query = mock_list.call_args.args[2]
    assert (query.sort, query.limit) == ("priority", 100)


def test_a_profile_without_the_inbox_section_cannot_search_message_text() -> None:
    from app.api.inbox.listing import ThreadPage
    from app.api.inbox.routes import get_inbox_threads

    session = _mock_session_with_case(None)
    reader = Principal(
        company_id=uuid4(),
        owner_id=uuid4(),
        email="reader@example.test",
        access=Access(role="manager", sections=frozenset({"dashboard"})),
    )
    with (
        patch("app.api.inbox.routes.Session", return_value=session),
        patch("app.api.inbox.routes.list_threads", return_value=ThreadPage([], 0, False)) as mock_list,
    ):
        get_inbox_threads(engine=MagicMock(), search="NL91ABNA", principal=reader)

    assert mock_list.call_args.args[2].search == ""


def test_get_inbox_thread_single_case_validation_and_lookup() -> None:
    from app.api.inbox.routes import get_inbox_thread

    session = _mock_session_with_case(None)
    with patch("app.api.inbox.routes.Session", return_value=session):
        with pytest.raises(HTTPException) as bad_id:
            get_inbox_thread("bad-uuid", engine=MagicMock(), principal=PRINCIPAL)
        assert bad_id.value.status_code == 400

        with pytest.raises(HTTPException) as not_found:
            get_inbox_thread(str(uuid4()), engine=MagicMock(), principal=PRINCIPAL)
        assert not_found.value.status_code == 404

    cid = uuid4()
    fake_case = SimpleNamespace(id=cid, company_id=PRINCIPAL.company_id)
    session_hit = _mock_session_with_case(fake_case)
    fake_thread = {"id": f"case-{cid}", "caseId": str(cid), "status": "needs_approval"}
    with (
        patch("app.api.inbox.routes.Session", return_value=session_hit),
        patch("app.api.inbox.routes._assemble_cases", return_value=[fake_thread]),
    ):
        res = get_inbox_thread(f"case-{cid}", engine=MagicMock(), principal=PRINCIPAL)
    assert res == {"thread": fake_thread}


def test_agent_coverage_fact_and_research_date_filters() -> None:
    from app.api.agent.routes import _message_coverage_fact
    from app.contracts import Intent, PlanStep
    from app.pipeline.concierge_reads import _extract_inbox_search_filters
    from app.superagent import research

    now = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
    session = MagicMock()
    session.execute.return_value.all.return_value = [
        ("gmail", False, 140, datetime(2026, 9, 1, 8, 0, tzinfo=UTC), datetime(2026, 11, 24, 15, 0, tzinfo=UTC)),
        ("whatsapp", True, 22, datetime(2026, 10, 5, 9, 30, tzinfo=UTC), datetime(2026, 11, 25, 9, 0, tzinfo=UTC)),
    ]
    fact = _message_coverage_fact(session, PRINCIPAL.company_id, now)
    assert "Gmail (Inbox): 140 messages" in fact
    assert "from 2026-09-01" in fact
    assert "WhatsApp (Chats): 22 messages" in fact
    assert "0 days ago" in fact

    q, df, dt, ch = _extract_inbox_search_filters("boiler leak from:2026-10-01 to:2026-10-31 channel:whatsapp")
    assert q == "boiler leak"
    assert str(df) == "2026-10-01"
    assert str(dt) == "2026-10-31"
    assert ch == "whatsapp"

    with patch("app.superagent.lookups.search_messages", return_value=[]) as mock_search:
        deps = research.SuperAgentDeps(MagicMock(), MagicMock(), PRINCIPAL.company_id, None)
        text, hits = research._messages_filtered(
            deps, "", date_from="2026-10-01", date_to="2026-10-31", channel="gmail"
        )
    assert (text, hits) == ("", 0)
    assert str(mock_search.call_args.kwargs["date_from"]) == "2026-10-01"
    assert str(mock_search.call_args.kwargs["date_to"]) == "2026-10-31"
    assert mock_search.call_args.kwargs["channel"] == "gmail"
    _ = PlanStep(intent=Intent.search_inbox, case_id=None, task_ref=None, text="x", view=None)


def test_retry_blocked_approval_requeues_with_suffix_and_unchanged_text() -> None:
    from app.api.inbox.routes import ApprovalDecideRequest, decide_approval
    from app.contracts import ActionType, ButtonChoice, OutboundMode
    from app.db.enums import ActionStatus, ApprovalStatus
    from app.pipeline.approvals import Decision

    action_id = uuid4()
    approval_id = uuid4()
    case_id = uuid4()
    body = "Hi Kanak,\n\nLet us schedule a call this week."
    action_obj = SimpleNamespace(
        id=action_id,
        company_id=PRINCIPAL.company_id,
        case_id=case_id,
        type=ActionType.reply_draft,
        status=ActionStatus.approved,
        draft_version=1,
        payload={
            "kind": "reply_draft",
            "channel": "gmail",
            "compose": True,
            "owner_to": "kanak.c@seedicon.com",
            "body_variants": [body],
            "send_mode": "send",
        },
        context_ref=[],
    )
    approval_obj = SimpleNamespace(
        id=approval_id,
        company_id=PRINCIPAL.company_id,
        action_id=action_id,
        draft_version=1,
        status=ApprovalStatus.approved,
        choice=ButtonChoice.d1,
        decided_at=datetime(2026, 12, 5, 10, 0, tzinfo=UTC),
    )
    case_obj = SimpleNamespace(id=case_id, company_id=PRINCIPAL.company_id, state=CaseState.open, summary="Proposal")

    session = _mock_session_with_case(None)
    session.get.return_value = SimpleNamespace(
        id=PRINCIPAL.company_id, paused=False, outbound_mode=OutboundMode.draft
    )
    session.scalar.return_value = None  # no prior Send row

    target = SimpleNamespace(approval=approval_obj, action=action_obj, case=case_obj)
    with (
        patch("app.api.inbox.routes.Session", return_value=session),
        patch("app.api.inbox.routes.inbox_decide.resolve", return_value=target),
        patch(
            "app.api.inbox.routes.dashboard_decisions.decide_approval",
            return_value=Decision("execute", action_id, 1, 0),
        ) as mock_decide,
        patch("app.api.inbox.routes.dashboard_decisions.edit_approval") as mock_edit,
        patch("app.api.inbox.routes.enqueue.enqueue_execute") as mock_enqueue,
    ):
        res = decide_approval(
            str(approval_id),
            ApprovalDecideRequest(
                choice="d1",
                edited_text=body,
                send_mode="send",
                to="kanak.c@seedicon.com",
            ),
            engine=MagicMock(),
            client=MagicMock(),
            principal=PRINCIPAL,
        )

    assert res["status"] == "approved"
    mock_edit.assert_not_called()
    mock_decide.assert_called_once()
    assert mock_enqueue.call_args.kwargs["suffix"].startswith("retry:")


def test_send_draft_applies_recipients_after_edit_decision() -> None:
    from app.api.inbox.drafts import SendDraftRequest, send_draft
    from app.contracts import ActionType
    from app.db.enums import ActionStatus, ApprovalStatus
    from app.pipeline.approvals import Decision

    action_id = uuid4()
    approval_id = uuid4()
    case_id = uuid4()
    action_obj = SimpleNamespace(
        id=action_id,
        company_id=PRINCIPAL.company_id,
        case_id=case_id,
        type=ActionType.reply_draft,
        status=ActionStatus.pending_approval,
        draft_version=1,
        payload={"kind": "reply_draft", "channel": "gmail", "compose": True, "body_variants": ["Old"]},
        context_ref=[],
    )
    approval_obj = SimpleNamespace(
        id=approval_id,
        company_id=PRINCIPAL.company_id,
        action_id=action_id,
        draft_version=1,
        status=ApprovalStatus.pending,
        choice=None,
        decided_at=None,
    )
    session = _mock_session_with_case(None)
    session.get.return_value = SimpleNamespace(id=PRINCIPAL.company_id, paused=False)
    session.scalar.return_value = action_obj
    target = SimpleNamespace(approval=approval_obj, action=action_obj, case=None)
    events: list[str] = []

    def _fake_decide(*_a: object, **_k: object) -> object:
        events.append("decide")
        return SimpleNamespace(decision=Decision("execute", action_id, 2, 0), local=False)

    def _fake_set_rec(*_a: object, **_k: object) -> None:
        events.append("set_recipients")

    with (
        patch("app.api.inbox.drafts.Session", return_value=session),
        patch("app.api.inbox.drafts.inbox_decide.resolve", return_value=target),
        patch("app.api.inbox.drafts.inbox_decide.guard", return_value=None),
        patch("app.api.inbox.drafts.inbox_decide.decide", side_effect=_fake_decide),
        patch("app.api.inbox.drafts.set_recipients", side_effect=_fake_set_rec),
        patch("app.api.inbox.drafts.enqueue.enqueue_execute"),
    ):
        res = send_draft(
            str(action_id),
            SendDraftRequest(to="kanak.c@seedicon.com", body="Updated body"),
            engine=MagicMock(),
            client=MagicMock(),
            principal=PRINCIPAL,
        )

    assert res["status"] == "approved"
    assert events == ["decide", "set_recipients"]
