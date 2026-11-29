"""Whose thread it is, for the label: one rule shared by the thread list's filters and the thread itself."""

from collections.abc import Mapping, Sequence
from typing import Any

from app.context.sender_label import SenderLabel, resolve_sender_label, role_hint_of
from app.db.enums import PersonKind

_CONTRACTOR_ADDRESS_HINTS = ("chahalbouw.nl", "contractor", "loodgieter")


def contractor_hint(person_kind: PersonKind | None, sender: str, all_senders: Sequence[str]) -> bool:
    return (
        person_kind is PersonKind.contractor
        or any(hint in sender.lower() for hint in _CONTRACTOR_ADDRESS_HINTS)
        or any("chahalbouw.nl" in (s or "").lower() for s in all_senders)
    )


def thread_label(
    *,
    person_kind: PersonKind | None,
    trade: str | None,
    is_lease_party: bool,
    sender: str,
    all_senders: Sequence[str],
    understanding: Mapping[str, Any],
    meta: Mapping[str, Any] | None,
) -> SenderLabel:
    return resolve_sender_label(
        person_kind=person_kind,
        trade=trade,
        is_lease_party=is_lease_party,
        contractor_hint=contractor_hint(person_kind, sender, all_senders),
        role_hint=role_hint_of(dict(understanding), dict(meta) if meta is not None else None),
    )
