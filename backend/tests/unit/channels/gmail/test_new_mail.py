"""A brand-new mail (no thread): sent without a threadId, with Cc/Bcc headers (ADR 0022)."""

import base64
from email import message_from_bytes
from typing import Any

from app.channels.gmail.drafts import GoogleDrafts, build_mime
from app.contracts import DraftRequest

REQUEST = DraftRequest(
    "k", "", "to@example.test", "Onderwerp", "Hallo", cc=("kopie@example.test",), bcc=("stil@example.test",)
)


class _Call:
    def __init__(self, result: dict[str, Any]) -> None:
        self.result = result

    def execute(self, **_: Any) -> dict[str, Any]:
        return self.result


class _Service:
    """Records what the adapter asks Gmail for; a new mail must never look up a thread."""

    def __init__(self, drafts: list[dict[str, Any]] | None = None) -> None:
        self.sent: list[dict[str, Any]] = []
        self.created: list[dict[str, Any]] = []
        self._existing = drafts or []

    def users(self) -> "_Service":
        return self

    def messages(self) -> "_Service":
        return self

    def drafts(self) -> "_Drafts":
        return _Drafts(self)

    def threads(self) -> Any:
        raise AssertionError("a new mail has no thread to look up")

    def send(self, userId: str, body: dict[str, Any]) -> _Call:  # noqa: N803 - Gmail's parameter name
        self.sent.append(body)
        return _Call({"id": "m-1"})


class _Drafts:
    def __init__(self, service: _Service) -> None:
        self.service = service

    def list(self, **_: Any) -> _Call:
        return _Call({"drafts": [{"id": d["id"], "message": d["message"]} for d in self.service._existing]})

    def get(self, userId: str, id: str, format: str) -> _Call:  # noqa: N803 - Gmail's parameter names
        return _Call(next(d for d in self.service._existing if d["id"] == id))

    def create(self, userId: str, body: dict[str, Any]) -> _Call:  # noqa: N803
        self.service.created.append(body)
        return _Call({"id": "r-new"})


def test_headers_carry_cc_and_bcc() -> None:
    mime = message_from_bytes(build_mime("me@example.test", REQUEST))
    assert (mime["To"], mime["Cc"], mime["Bcc"]) == ("to@example.test", "kopie@example.test", "stil@example.test")


def test_a_new_mail_is_sent_without_a_thread() -> None:
    service = _Service()
    assert GoogleDrafts(service, "me@example.test").send_reply(REQUEST) == "m-1"
    [body] = service.sent
    assert "threadId" not in body
    assert b"Subject: Onderwerp" in base64.urlsafe_b64decode(body["raw"] + "==")


def test_a_new_mail_draft_has_no_thread() -> None:
    service = _Service()
    assert GoogleDrafts(service, "me@example.test").create_draft(REQUEST) == "r-new"
    assert "threadId" not in service.created[0]["message"]


def test_a_retried_new_mail_draft_is_found_by_its_key_whatever_thread_gmail_gave_it() -> None:
    headers = [{"name": "X-EstateOS-Key", "value": REQUEST.key_token}]
    earlier = {"id": "r-old", "message": {"threadId": "gmail-made-one", "payload": {"headers": headers}}}
    service = _Service([earlier])
    assert GoogleDrafts(service, "me@example.test").create_draft(REQUEST) == "r-old"
    assert service.created == []
