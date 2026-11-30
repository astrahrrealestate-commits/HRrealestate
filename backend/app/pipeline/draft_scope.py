"""Which inbound message is drafted without being asked (ADR 0021).

Triage's `requires_reply` alone left too much of Harjot's inbox without a draft. Urgent mail and mail from a person
involved with a property is drafted too, as an optional draft: none is better than an empty one. Spam, suspicious mail,
automated addresses and every other channel stay as triage judged them.
"""

import re

from app.contracts import Category, Channel, SenderRole, Understanding, Urgency

_URGENT = frozenset({Urgency.high, Urgency.emergency})
_PEOPLE = frozenset({SenderRole.tenant, SenderRole.contractor, SenderRole.legal, SenderRole.vve, SenderRole.prospect})
_AUTOMATED = re.compile(
    r"no[._-]?reply|do[._-]?not[._-]?reply|mailer-daemon|^notifications?$|geen[._-]?antwoord|niet[._-]?beantwoorden|"
    r"bounce|postmaster",
    re.IGNORECASE,
)


def wants_draft(und: Understanding, sender_identity: str, channel: Channel) -> bool:
    """True when the message should get a draft. The sender address only ever narrows this."""
    if und.requires_reply:
        return True
    if channel is not Channel.gmail or und.suspicious.flag or und.category is Category.spam:
        return False
    if _AUTOMATED.search(sender_identity.split("@")[0]):
        return False
    return und.urgency in _URGENT or und.sender_role in _PEOPLE
