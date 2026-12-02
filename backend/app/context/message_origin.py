"""What a stored message's metadata says about its origin (M13): reloaded history, Harjot's own mail, quoted text."""

from collections.abc import Iterable, Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import Channel
from app.core.settings import get_settings
from app.db.models import AllowedUser, ChannelAccount, MessageRow, OwnerAccount


def owner_emails(session: Session, company_id: UUID) -> frozenset[str]:
    """Addresses Harjot's team mails from: owner account, whitelisted users, configured owner email."""
    emails = [
        *session.scalars(select(OwnerAccount.email).where(OwnerAccount.company_id == company_id)),
        *session.scalars(select(AllowedUser.email).where(AllowedUser.company_id == company_id)),
        get_settings().owner_email,
    ]
    return frozenset(e.strip().lower() for e in emails if e and e.strip())


def mailbox_addresses(session: Session, company_id: UUID) -> frozenset[str]:
    """Every mailbox the company has connected."""
    addresses = session.scalars(
        select(ChannelAccount.address).where(
            ChannelAccount.company_id == company_id, ChannelAccount.channel == Channel.gmail
        )
    )
    return frozenset(a.strip().lower() for a in addresses)


def is_history(msg: MessageRow) -> bool:
    """Reloaded old mail: read, linked and remembered, but never drafted or announced."""
    return (msg.meta or {}).get("history") is True


def is_owner_authored(msg: MessageRow) -> bool:
    """Inbound mail whose sender is one of Harjot's addresses: his own words copied into the mailbox. From can be
    forged, so this only stops a draft; nothing it says counts as an approval."""
    return (msg.meta or {}).get("owner_authored") is True


def _untagged(address: str) -> str:
    clean = address.strip().lower()
    local, at, domain = clean.rpartition("@")
    return f"{local.split('+', 1)[0]}@{domain}" if at else clean


def is_from_owner(msg: MessageRow, own_addresses: frozenset[str] = frozenset()) -> bool:
    """True when the message was sent by the owner/team (outbound, owner_authored, or from an owned address)."""
    from app.contracts import Direction

    if msg.direction is Direction.outbound or is_owner_authored(msg):
        return True
    if not own_addresses:
        return False
    norm_own = {_untagged(a) for a in own_addresses if a}
    return _untagged(msg.sender_identity or "") in norm_own


def company_own_addresses(session: Session, company_id: UUID) -> frozenset[str]:
    """All owner emails and connected Gmail mailbox addresses for the company."""
    return owner_emails(session, company_id) | mailbox_addresses(session, company_id)


def reply_all_cc(
    to_list: Sequence[str] | None,
    cc_list: Sequence[str] | None,
    primary_to: str | None = None,
    own_addresses: Iterable[str] = (),
) -> list[str]:
    """Deduplicated Cc addresses for Reply All, excluding primary_to and our own addresses."""
    excluded = {_untagged(a) for a in own_addresses if a and a.strip()}
    if primary_to and primary_to.strip():
        excluded.add(_untagged(primary_to))
    seen: dict[str, str] = {}
    for raw in (*(to_list or ()), *(cc_list or ())):
        addr = str(raw or "").strip()
        if not addr or "@" not in addr:
            continue
        if _untagged(addr) in excluded or addr.lower() in seen:
            continue
        seen[addr.lower()] = addr
    return list(seen.values())


def full_text(msg: MessageRow) -> str:
    """The mail as received, quoted history included; `text` alone when ingestion stripped nothing."""
    stored = (msg.meta or {}).get("full_text")
    return stored if isinstance(stored, str) and stored.strip() else msg.text
