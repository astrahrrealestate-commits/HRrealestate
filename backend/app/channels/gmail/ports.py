"""Gmail inbound ports: mailbox history/fetch/watch and the Pub/Sub push notice."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol, runtime_checkable

from app.channels.gmail.models import GmailMessage
from app.core.errors import EstateOSError


class HistoryExpiredError(EstateOSError):
    """startHistoryId is older than Gmail keeps (HTTP 404): resync from `message_ids_since`."""


@dataclass(frozen=True)
class HistoryPage:
    message_ids: list[str]  # messagesAdded only, deduplicated, in history order
    history_id: int  # mailbox history id at the time of the call
    next_page_token: str | None = None
    inbox_added: list[str] = field(default_factory=list)  # gained the INBOX label (e.g. "Not spam"), deduplicated


@dataclass(frozen=True)
class WatchResult:
    history_id: int
    expiration: datetime


@dataclass(frozen=True)
class PushNotice:
    email: str
    history_id: int
    message_id: str | None = None  # Pub/Sub message id (dedupe/audit)
    extra: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class MessageListPage:
    message_ids: list[str]
    next_page_token: str | None = None


@dataclass(frozen=True)
class MailboxDraft:
    id: str
    message: GmailMessage


@dataclass(frozen=True)
class DraftListPage:
    drafts: list[MailboxDraft]
    next_page_token: str | None = None


class GmailMailbox(Protocol):
    def history_since(self, start_history_id: int, page_token: str | None = None) -> HistoryPage: ...

    def get_message(self, message_id: str) -> GmailMessage: ...

    def watch(self, topic: str) -> WatchResult: ...

    def current_history_id(self) -> int: ...

    def message_ids_since(self, after: datetime) -> list[str]: ...


@runtime_checkable
class GmailFolderMailbox(GmailMailbox, Protocol):
    """Extended mailbox operations for Spam and Gmail Drafts inspection/triage."""

    def can_modify_labels(self) -> bool: ...

    def list_spam(
        self, q: str | None = None, max_results: int = 50, page_token: str | None = None
    ) -> MessageListPage: ...

    def unmark_spam(self, message_id: str) -> None: ...

    def trash_spam(self, message_id: str) -> None: ...

    def list_drafts(self, max_results: int = 50, page_token: str | None = None) -> DraftListPage: ...
