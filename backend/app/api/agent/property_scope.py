"""Scope a Super Agent question to the property it names.

A question like "tickets for Prinsengracht" must be answered for that street, and one naming a street the company
does not have must say so, instead of listing the portfolio's top cases. Streets are recognised by their Dutch
suffix; a question that names none is not scoped.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from app.llm.agents.owner_qa import CaseBrief

_STREET = re.compile(
    r"\b([a-zà-ÿ]+(?:gracht|straat|laan|weg|plein|singel|kade|dijk|steeg|hof|dreef|pad|allee|park|markt|wal|veld|haven|veste|plantsoen|passage|baan))\b(?:\s+(\d+[a-z0-9\-]*))?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PropertyScope:
    kind: Literal["none", "scoped", "unknown"]
    street: str = ""  # the first named street the portfolio does not have (kind "unknown")
    briefs: tuple[CaseBrief, ...] = ()  # the cases of the named property (kind "scoped")


_PERSON_QUERY = re.compile(
    r"\b(?:from|van|with|met|to|aan|email|emails|mail|mails|messages?|conversations?|berichten)\b",
    re.IGNORECASE,
)
_ADDRESS_CONTEXT = re.compile(
    r"(?:\b\d+[a-z]?\b|\b(?:unit|units|property|properties|pand|panden|apartment|appartement|woning|tickets?\s+(?:for|at|on)|op|aan\s+de)\b)",
    re.IGNORECASE,
)


def property_scope(
    query: str,
    units: Sequence[tuple[str, str | None]],
    briefs: Sequence[CaseBrief],
    person_names: Sequence[str] = (),
) -> PropertyScope:
    """`units` are the company's (label, address) pairs; `briefs` its case summaries (labels carry the address)."""
    hits = _STREET.findall(query)
    if not hits:
        return PropertyScope("none")
    streets = list(dict.fromkeys((s.lower(), n.lower()) for s, n in hits))
    lowered = query.lower()
    matched = [
        (label, address)
        for label, address in units
        if any(s in label.lower() or s in (address or "").lower() for s, _ in streets)
    ]
    if not matched:
        person_tokens = {tok for name in person_names for tok in re.findall(r"[a-zà-ÿ]+", name.lower())}
        has_address_hint = bool(_ADDRESS_CONTEXT.search(query))
        if any(s in person_tokens for s, _ in streets) or (_PERSON_QUERY.search(query) and not has_address_hint):
            return PropertyScope("none")
        s0, n0 = streets[0]
        return PropertyScope("unknown", street=f"{s0.capitalize()} {n0}".strip())
    exact = [u for u in matched if u[0].lower() in lowered]
    if not exact and any(n for _, n in streets):
        numbered = [
            u
            for u in matched
            if any(
                n
                and (
                    re.search(rf"\b{re.escape(n)}\b", u[0].lower())
                    or re.search(rf"\b{re.escape(n)}\b", (u[1] or "").lower())
                )
                for _, n in streets
            )
        ]
        if not numbered:
            s0, n0 = next(((s, n) for s, n in streets if n), streets[0])
            return PropertyScope("unknown", street=f"{s0.capitalize()} {n0}".strip())
        exact = numbered
    wanted = [label.lower() for label, _ in (exact or matched)]
    return PropertyScope("scoped", briefs=tuple(b for b in briefs if any(w in b.label.lower() for w in wanted)))
