"""Gmail adapter construction — compose- and send-scoped credentials live only here, in separate token files.

`gmail.compose` can technically call `messages.send` as well, so the OAuth scope alone does not stop the drafts
token from sending. The separation is enforced in code: `assert_allowed` limits `send_message` to the owner's own
email addresses, and tenant replies only ever use `build_gmail_sender` (GMAIL_REPLY_SEND_CREDENTIALS_FILE).
"""

import json
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from app.channels import google_store
from app.channels.gmail.drafts import COMPOSE_SCOPES, SEND_SCOPES, FakeDrafts, GmailDrafts, GoogleDrafts
from app.channels.gmail.fake import FakeMailbox
from app.core.errors import UnsafeConfigurationError
from app.core.settings import Settings
from app.sender.settings import SenderSettings

_DRAFT_CAPABLE_SCOPES = frozenset(
    {
        *COMPOSE_SCOPES,
        "https://www.googleapis.com/auth/gmail.modify",
        "https://mail.google.com/",
    }
)

_SEND_CAPABLE_SCOPES = frozenset(
    {
        "https://www.googleapis.com/auth/gmail.send",
        "https://www.googleapis.com/auth/gmail.modify",
        "https://mail.google.com/",
    }
)


def _connected_credentials(
    settings: Settings, required_scopes: frozenset[str], address: str | None = None
) -> Path | None:
    """Unified owner Google credentials (Connections modal / S3 store) when they cover the mailbox and scopes."""
    path = google_store.refresh(settings)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    email = str(data.get("email") or "").strip().lower()
    if not email or (address is not None and email != address.strip().lower()):
        return None
    scopes = set(data.get("scopes") or ())
    if not (required_scopes & scopes):
        return None
    return path


def _connected_draft_credentials(settings: Settings, address: str) -> Path | None:
    """Unified owner Google credentials (Connections modal / S3 store) when they cover this mailbox and composing."""
    return _connected_credentials(settings, _DRAFT_CAPABLE_SCOPES, address)


def _connected_send_credentials(settings: Settings, address: str | None = None) -> Path | None:
    """Unified owner Google credentials when they cover sending (gmail.send or gmail.modify)."""
    return _connected_credentials(settings, _SEND_CAPABLE_SCOPES, address)


def build_gmail_drafts(
    settings: Settings, sender: SenderSettings, address: str, fake_mailbox: FakeMailbox | None = None
) -> GmailDrafts:
    if settings.gmail_provider == "fake":
        if fake_mailbox is None:
            raise UnsafeConfigurationError("fake gmail drafts need the fake mailbox they write into")
        return FakeDrafts(fake_mailbox)
    if sender.gmail_send_credentials_file:
        creds = Credentials.from_authorized_user_file(str(sender.gmail_send_credentials_file), COMPOSE_SCOPES)
    elif owner_file := _connected_draft_credentials(settings, address):
        # The unified login file keeps the scopes it was granted (gmail.modify covers compose); refreshing with another
        # scope string causes Google OAuth to reject with invalid_scope.
        creds = Credentials.from_authorized_user_file(str(owner_file), None)
    else:
        raise UnsafeConfigurationError("gmail drafts need GMAIL_SEND_CREDENTIALS_FILE (gmail.compose scope)")
    return GoogleDrafts(build("gmail", "v1", credentials=creds, cache_discovery=False), address)


def gmail_send_configured(settings: Settings, sender: SenderSettings) -> bool:
    """Tenant Gmail replies need `GMAIL_REPLY_SEND_CREDENTIALS_FILE` or a connected owner Google token."""
    return (
        settings.gmail_provider == "fake"
        or sender.gmail_reply_send_credentials_file is not None
        or _connected_send_credentials(settings) is not None
    )


def build_gmail_sender(
    settings: Settings, sender: SenderSettings, address: str, fake_mailbox: FakeMailbox | None = None
) -> GmailDrafts:
    """Adapter for `send_reply` (live send), using GMAIL_REPLY_SEND_CREDENTIALS_FILE or connected owner token."""
    if settings.gmail_provider == "fake":
        if fake_mailbox is None:
            raise UnsafeConfigurationError("fake gmail sending needs the fake mailbox it writes into")
        return FakeDrafts(fake_mailbox)
    if sender.gmail_reply_send_credentials_file:
        creds = Credentials.from_authorized_user_file(str(sender.gmail_reply_send_credentials_file), SEND_SCOPES)
    elif owner_file := _connected_send_credentials(settings, address):
        creds = Credentials.from_authorized_user_file(str(owner_file), None)
    else:
        raise UnsafeConfigurationError("tenant replies need GMAIL_REPLY_SEND_CREDENTIALS_FILE (gmail.send scope)")
    return GoogleDrafts(build("gmail", "v1", credentials=creds, cache_discovery=False), address)
