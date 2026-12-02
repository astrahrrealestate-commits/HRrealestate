"""Which inbound message is drafted without being asked (ADR 0021).

Triage's `requires_reply` alone left too much of Harjot's inbox without a draft. Urgent mail and mail from a person
involved with a property is drafted too, as an optional draft: none is better than an empty one. Spam, suspicious mail,
automated/bounce/out-of-office addresses and every other channel stay without a reply draft.
"""

from collections.abc import Mapping
from typing import Any

from app.contracts import Category, Channel, SenderRole, Understanding, Urgency
from app.core.email_signals import is_automated_sender, is_bounce_message, is_ooo_message

_URGENT = frozenset({Urgency.high, Urgency.emergency})
_PEOPLE = frozenset({SenderRole.tenant, SenderRole.contractor, SenderRole.legal, SenderRole.vve, SenderRole.prospect})


def wants_draft(
    und: Understanding,
    sender_identity: str,
    channel: Channel,
    meta: Mapping[str, Any] | None = None,
) -> bool:
    """True when the message should get a draft. Automated/bounce/OOO senders are never drafted to."""
    if channel is Channel.gmail and (
        is_automated_sender(sender_identity, meta)
        or is_bounce_message(sender_identity, meta=meta)
        or is_ooo_message(meta=meta)
    ):
        return False
    if und.requires_reply:
        return True
    if channel is not Channel.gmail or und.suspicious.flag or und.category is Category.spam:
        return False
    return und.urgency in _URGENT or und.sender_role in _PEOPLE
