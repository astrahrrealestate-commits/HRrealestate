"""Contract tests for GmailFolderMailbox (FakeMailbox & GoogleMailbox): Spam and Drafts folder operations."""

import base64
import json
from email.message import EmailMessage
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from googleapiclient.discovery import build
from googleapiclient.http import HttpMockSequence

from app.channels.gmail.fake import FakeMailbox, MemoryMailboxStore
from app.channels.gmail.google import GmailApiError, GoogleMailbox
from app.channels.gmail.ports import GmailFolderMailbox

ADDRESS = "hausverwaltung@example.test"


def _raw(subject: str, sender: str = "spammer@example.test", body: str = "hello") -> bytes:
    m = EmailMessage()
    m["From"] = sender
    m["To"] = ADDRESS
    m["Subject"] = subject
    m.set_content(body)
    return m.as_bytes()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _ok(body: dict[str, Any]) -> tuple[dict[str, str], str]:
    return {"status": "200"}, json.dumps(body)


class RecordingHttp(HttpMockSequence):  # type: ignore[misc]
    def __init__(self, responses: list[tuple[dict[str, str], str]]) -> None:
        super().__init__(responses)
        self.calls: list[tuple[str, str, dict[str, list[str]], Any]] = []

    def request(self, uri: str, method: str = "GET", body: Any = None, headers: Any = None, **kw: Any) -> Any:
        parts = urlsplit(uri)
        self.calls.append((method, parts.path, parse_qs(parts.query), json.loads(body) if body else None))
        return super().request(uri, method, body, headers, **kw)


def test_fake_mailbox_spam_list_rescue_and_trash() -> None:
    box = FakeMailbox(ADDRESS, MemoryMailboxStore())
    assert isinstance(box, GmailFolderMailbox)
    assert box.can_modify_labels() is True

    spam1 = box.add_message(_raw("Cheap loans", body="Click here now"), labels=["SPAM"])
    spam2 = box.add_message(_raw("Tenant invoice", sender="tenant@example.nl", body="Rent receipt"), labels=["SPAM"])
    inbox1 = box.add_message(_raw("Normal mail"), labels=["INBOX"])

    all_spam = box.list_spam()
    assert set(all_spam.message_ids) == {spam1, spam2}
    assert inbox1 not in all_spam.message_ids

    filtered = box.list_spam(q="invoice")
    assert filtered.message_ids == [spam2]

    # Rescue spam2 -> INBOX: removes SPAM, adds INBOX, records inbox_added in history
    before_history = box.current_history_id()
    box.unmark_spam(spam2)
    assert spam2 not in box.list_spam().message_ids
    assert spam2 in box.history_since(before_history).inbox_added

    # Trash spam1 -> TRASH: removes SPAM
    box.trash_spam(spam1)
    assert box.list_spam().message_ids == []


def test_fake_mailbox_lists_draft_labeled_messages() -> None:
    box = FakeMailbox(ADDRESS, MemoryMailboxStore())
    draft_id = box.add_message(_raw("Draft Subject", sender=ADDRESS, body="WIP text"), labels=["DRAFT"])
    box.add_message(_raw("Sent Subject", sender=ADDRESS, body="Already sent"), labels=["SENT"])

    page = box.list_drafts()
    assert len(page.drafts) == 1
    assert page.drafts[0].id == f"draft-{draft_id}"
    assert page.drafts[0].message.id == draft_id


def test_google_mailbox_spam_and_drafts_calls() -> None:
    responses = [
        _ok({"messages": [{"id": "s1"}], "nextPageToken": "tok2"}),
        _ok({"id": "s1", "threadId": "t1", "labelIds": ["SPAM"]}),
        _ok({"id": "s1", "threadId": "t1", "labelIds": ["TRASH"]}),
        _ok({"drafts": [{"id": "d1"}], "nextPageToken": None}),
        _ok(
            {
                "id": "d1",
                "message": {
                    "id": "m1",
                    "threadId": "t2",
                    "labelIds": ["DRAFT"],
                    "historyId": "10",
                    "internalDate": "1759737600000",
                    "raw": _b64(_raw("Google Draft", sender=ADDRESS, body="Hello from Gmail")),
                },
            }
        ),
    ]
    http = RecordingHttp(responses)
    box = GoogleMailbox(build("gmail", "v1", http=http, static_discovery=True), ADDRESS, can_modify=True)
    assert isinstance(box, GmailFolderMailbox)
    assert box.can_modify_labels() is True

    spam = box.list_spam(q="promo", max_results=10)
    assert spam.message_ids == ["s1"]
    assert spam.next_page_token == "tok2"
    assert http.calls[0][2]["labelIds"] == ["SPAM"]
    assert http.calls[0][2]["includeSpamTrash"] == ["true"]
    assert http.calls[0][2]["q"] == ["promo"]

    box.unmark_spam("s1")
    assert http.calls[1][0] == "POST"
    assert http.calls[1][3] == {"removeLabelIds": ["SPAM"], "addLabelIds": ["INBOX"]}

    box.trash_spam("s1")
    assert http.calls[2][0] == "POST"
    assert http.calls[2][1].endswith("/messages/s1/trash")

    drafts = box.list_drafts()
    assert len(drafts.drafts) == 1
    assert drafts.drafts[0].id == "d1"


def test_google_mailbox_read_only_refuses_spam_mutations() -> None:
    http = RecordingHttp([])
    box = GoogleMailbox(build("gmail", "v1", http=http, static_discovery=True), ADDRESS, can_modify=False)
    assert box.can_modify_labels() is False
    with pytest.raises(GmailApiError) as exc_unmark:
        box.unmark_spam("s1")
    assert exc_unmark.value.status == 403
    with pytest.raises(GmailApiError) as exc_trash:
        box.trash_spam("s1")
    assert exc_trash.value.status == 403
    assert http.calls == []
