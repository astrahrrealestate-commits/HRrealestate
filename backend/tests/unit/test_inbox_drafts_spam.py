"""Unit tests for Drafts and Spam API handlers, validation, and architectural import boundaries."""

import ast
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.inbox import drafts, spam
from app.api.v1.auth import Principal
from app.channels.gmail.fake import FakeMailbox, MemoryMailboxStore
from app.contracts import Urgency
from app.db.enums import ApprovalStatus
from app.db.models import Approval

ROOT = Path(__file__).resolve().parents[2]


def _principal() -> Principal:
    return Principal(
        company_id=uuid4(),
        owner_id=uuid4(),
        email="owner@estateos.nl",
    )


def _raw_email(subject: str, sender: str, to: str, body: str) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    return msg.as_bytes()


def test_draft_and_spam_routers_register_expected_routes() -> None:
    draft_routes = {(tuple(sorted(r.methods or ())), r.path) for r in drafts.router.routes}
    assert (("GET",), "/drafts") in draft_routes
    assert (("POST",), "/drafts") in draft_routes
    assert (("PATCH",), "/drafts/{draft_id}") in draft_routes
    assert (("POST",), "/drafts/{draft_id}/send") in draft_routes
    assert (("DELETE",), "/drafts/{draft_id}") in draft_routes

    spam_routes = {(tuple(sorted(r.methods or ())), r.path) for r in spam.router.routes}
    assert (("GET",), "/spam") in spam_routes
    assert (("POST",), "/spam/{message_id}/not-spam") in spam_routes
    assert (("POST",), "/spam/{message_id}/trash") in spam_routes

    routes_src = (ROOT / "app/api/inbox/routes.py").read_text(encoding="utf-8")
    assert "router.include_router(drafts_router)" in routes_src
    assert "router.include_router(spam_router)" in routes_src


def test_draft_email_and_subject_validation() -> None:
    assert drafts._valid_email("  Tenant@Example.NL ") == "tenant@example.nl"
    with pytest.raises(HTTPException) as exc:
        drafts._valid_email("not-an-email")
    assert exc.value.status_code == 422

    assert drafts._clean_subject("  Hello\r\nWorld  ") == "HelloWorld"


def test_list_drafts_combines_estateos_and_gmail_sources() -> None:
    principal = _principal()
    action_id = uuid4()
    approval_id = uuid4()
    case_id = uuid4()
    now = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)

    approval = Approval(
        id=approval_id,
        company_id=principal.company_id,
        action_id=action_id,
        draft_version=1,
        urgency=Urgency.normal,
        status=ApprovalStatus.pending,
    )

    mailbox = FakeMailbox("owner@estateos.nl", MemoryMailboxStore())
    mailbox.add_message(
        _raw_email("Gmail Draft Subject", "owner@estateos.nl", "bob@example.nl", "Draft written in Gmail"),
        labels=["DRAFT"],
    )
    deps = SimpleNamespace(gmail_mailbox=lambda _addr: mailbox)

    session = MagicMock()
    session.__enter__ = MagicMock(return_value=session)
    session.__exit__ = MagicMock(return_value=False)

    with (
        patch.object(drafts, "Session", return_value=session),
        patch.object(drafts, "_estateos_draft_items") as mock_eos,
        patch.object(drafts, "company_gmail_addresses", return_value=["owner@estateos.nl"]),
    ):
        mock_eos.return_value = [
            drafts.DraftItem(
                id=str(action_id),
                source="estateos",
                kind="reply",
                action_id=str(action_id),
                approval_id=str(approval.id),
                case_id=str(case_id),
                to=["anne@example.nl"],
                subject="Rent receipt",
                snippet="Hi Anne, attached is your receipt.",
                body="Hi Anne, attached is your receipt.",
                variants=["Hi Anne, attached is your receipt."],
                updated_at=now.isoformat(),
            )
        ]
        all_res = drafts.list_drafts(engine=MagicMock(), deps=deps, principal=principal)
        eos_res = drafts.list_drafts(engine=MagicMock(), deps=deps, principal=principal, source="estateos")
        gmail_res = drafts.list_drafts(engine=MagicMock(), deps=deps, principal=principal, source="gmail")
        filtered = drafts.list_drafts(engine=MagicMock(), deps=deps, principal=principal, q="Gmail Draft")

    assert all_res.counts.all == 2
    assert all_res.counts.estateos == 1
    assert all_res.counts.gmail == 1
    assert eos_res.total == 1
    assert gmail_res.total == 1
    assert len(filtered.items) == 1
    assert filtered.items[0].source == "gmail"


def test_list_spam_and_rescue_or_trash_via_fake_mailbox() -> None:
    principal = _principal()
    mailbox = FakeMailbox("owner@estateos.nl", MemoryMailboxStore())
    spam_id = mailbox.add_message(
        _raw_email("Suspicious offer", "phish@bad.test", "owner@estateos.nl", "Win a prize <script>x</script>"),
        labels=["SPAM"],
    )
    trash_id = mailbox.add_message(
        _raw_email("Lottery", "promo@bad.test", "owner@estateos.nl", "Claim now"),
        labels=["SPAM"],
    )
    deps = SimpleNamespace(gmail_mailbox=lambda _addr: mailbox, engine=MagicMock())

    session = MagicMock()
    session.__enter__ = MagicMock(return_value=session)
    session.__exit__ = MagicMock(return_value=False)

    with (
        patch.object(spam, "Session", return_value=session),
        patch.object(spam, "company_gmail_addresses", return_value=["owner@estateos.nl"]),
    ):
        listed = spam.list_spam_messages(engine=MagicMock(), deps=deps, principal=principal)
        assert listed.connected is True
        assert listed.can_modify is True
        assert {item.id for item in listed.items} == {spam_id, trash_id}

        with patch("app.api.inbox.routes.sync_gmail_accounts", return_value=1):
            rescued = spam.mark_not_spam(spam_id, engine=MagicMock(), deps=deps, principal=principal)
        assert rescued["ok"] is True
        assert rescued["synced"] == 1

        trashed = spam.trash_spam_message(trash_id, engine=MagicMock(), deps=deps, principal=principal)
        assert trashed["ok"] is True

        after = spam.list_spam_messages(engine=MagicMock(), deps=deps, principal=principal)
        assert after.items == []


def test_list_spam_when_gmail_disconnected_returns_empty_connected_false() -> None:
    principal = _principal()
    session = MagicMock()
    session.__enter__ = MagicMock(return_value=session)
    session.__exit__ = MagicMock(return_value=False)

    with (
        patch.object(spam, "Session", return_value=session),
        patch.object(spam, "company_gmail_addresses", return_value=[]),
    ):
        res = spam.list_spam_messages(engine=MagicMock(), deps=MagicMock(), principal=principal)
    assert res.connected is False
    assert res.can_modify is False
    assert res.items == []


@pytest.mark.parametrize(
    "rel_path",
    [
        "app/api/inbox/drafts.py",
        "app/api/inbox/spam.py",
        "app/api/inbox/mailbox_helpers.py",
    ],
)
def test_new_inbox_api_modules_respect_import_boundaries(rel_path: str) -> None:
    tree = ast.parse((ROOT / rel_path).read_text(encoding="utf-8"))
    forbidden_prefixes = ("app.sender", "app.workflows", "app.channels.gmail.drafts", "app.dev")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module]
        else:
            continue
        for mod in names:
            assert not mod.startswith(forbidden_prefixes), f"{rel_path} imports forbidden module {mod}"
