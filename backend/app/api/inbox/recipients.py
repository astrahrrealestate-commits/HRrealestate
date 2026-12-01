"""To/Cc/Bcc the signed-in owner typed in the send dialog (ADR 0022).

They are written to the action row by his own click only; no model output can carry these keys. The sender reads
them from that row and re-checks them before it claims the send.
"""

import re
from email.utils import getaddresses
from typing import Any

from fastapi import HTTPException

from app.contracts import ActionType, Channel
from app.contracts.action import OWNER_RECIPIENT_KEYS
from app.contracts.message import normalise_identity
from app.db.models import ActionRow

_EMAIL_ADDR_RE = re.compile(r"^[^@\s<>\"',]+@[^@\s<>\"',]+\.[^@\s<>\"',]+$")
MAX_COPIES = 20
NOT_AN_EMAIL = "recipients_apply_to_email_replies_only"
ALREADY_APPROVED = "already_approved_with_other_recipients"


def _sender_accepts(addr: str) -> bool:
    """The sender's own rule: refuse here, before an approval is used up on it."""
    try:
        normalise_identity(addr)
    except ValueError:
        return False
    return True


def _address(part: str, field_name: str) -> str:
    if any(ord(ch) < 32 for ch in part):
        raise HTTPException(status_code=422, detail=f"Invalid {field_name} address")
    parsed = getaddresses([part])  # one address per field: `parseaddr` would silently keep only the first of two
    addr = parsed[0][1].strip() if len(parsed) == 1 else ""
    if not _EMAIL_ADDR_RE.fullmatch(addr) or not _sender_accepts(addr):
        raise HTTPException(status_code=422, detail=f"Invalid {field_name} address: {part}")
    return addr


def _address_list(raw: list[str], field_name: str) -> list[str]:
    out: dict[str, str] = {}
    for item in raw:
        for part in (p.strip() for p in str(item).split(",")):
            if part:
                addr = _address(part, field_name)
                out.setdefault(addr.lower(), addr)
    if len(out) > MAX_COPIES:
        raise HTTPException(status_code=422, detail=f"Too many {field_name} addresses (max {MAX_COPIES})")
    return list(out.values())


def owner_recipients(to: str | None, cc: list[str], bcc: list[str], shown_to: str | None) -> dict[str, Any]:
    """The payload keys for this click, empty fields left out. 422 for anything that is not an address."""
    found: dict[str, Any] = {}
    for key, name, single in (("owner_to", "to", to), ("shown_to", "shown_to", shown_to)):
        if single and single.strip():
            found[key] = _address(single.strip(), name)
    for key, raw in (("cc", cc), ("bcc", bcc)):
        if addresses := _address_list(raw, key):
            found[key] = addresses
    return found


def for_action(action_type: ActionType, channel: object, recipients: dict[str, Any]) -> dict[str, Any]:
    """Typed addresses apply to email replies only (422 elsewhere); what the dialog merely showed is dropped there."""
    if action_type is ActionType.reply_draft and channel == Channel.gmail.value:
        return recipients
    if chosen_by_owner(recipients):
        raise HTTPException(status_code=422, detail=NOT_AN_EMAIL)
    return {}


def chosen_by_owner(recipients: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in recipients.items() if k != "shown_to"}


def require_unchanged(action: ActionRow, recipients: dict[str, Any]) -> None:
    """An approved draft keeps its recipients: a repeat click that names others is refused, never applied."""
    stored = action.payload or {}
    if any(stored.get(k) != v for k, v in chosen_by_owner(recipients).items()):
        raise HTTPException(status_code=409, detail=ALREADY_APPROVED)


def set_recipients(action: ActionRow, recipients: dict[str, Any]) -> None:
    """Replace, never merge: what an earlier click typed does not stick."""
    kept = {k: v for k, v in (action.payload or {}).items() if k not in OWNER_RECIPIENT_KEYS}
    action.payload = {**kept, **recipients}
