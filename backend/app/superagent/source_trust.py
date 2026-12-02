"""How far a web page Astra cites can be trusted, decided by the server from the page's host (never by the model).

`official`: a government, court or legal body. `reference`: a market or trade site, good for a price or a product but
not the rule itself. `unverified`: anything else, including a look-alike host. The host must be the listed domain or a
sub-domain of it, so `wetten.overheid.nl.evil.example` and `evil-wetten.overheid.nl` are unverified. Pure.
"""

from collections import Counter
from collections.abc import Sequence
from urllib.parse import urlsplit

from app.contracts.sourced_answer import Source
from app.pipeline.draft_research import FINANCE_DOMAINS, LEGAL_DOMAINS, MAINTENANCE_DOMAINS, MARKET_DOMAINS

OFFICIAL, REFERENCE, UNVERIFIED = "official", "reference", "unverified"

_OFFICIAL_DOMAINS = frozenset(
    {
        "wetten.overheid.nl",
        "omgevingswet.overheid.nl",
        "rijksoverheid.nl",
        "rechtspraak.nl",
        "huurcommissie.nl",
        "roz.nl",
        "iplo.nl",
        "waarderingskamer.nl",
        "autoriteitpersoonsgegevens.nl",
        "juridischloket.nl",
        "kvk.nl",
        "nvwa.nl",
        "amsterdam.nl",
        "belastingdienst.nl",
        "rvo.nl",
        "dnb.nl",
        "cbs.nl",
        "ec.europa.eu",
    }
)
_KNOWN = frozenset({*LEGAL_DOMAINS, *FINANCE_DOMAINS, *MARKET_DOMAINS, *MAINTENANCE_DOMAINS})
_REFERENCE_DOMAINS = _KNOWN - _OFFICIAL_DOMAINS


def _on(host: str, domains: frozenset[str]) -> bool:
    return any(host == d or host.endswith(f".{d}") for d in domains)


def web_trust(url: str) -> str:
    """`official`, `reference` or `unverified` for the page at `url`."""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return UNVERIFIED
    if _on(host, _OFFICIAL_DOMAINS):
        return OFFICIAL
    if _on(host, _REFERENCE_DOMAINS):
        return REFERENCE
    return UNVERIFIED


_MEANING = {
    OFFICIAL: "official sources are government and legal bodies",
    REFERENCE: "reference sources are market or trade sites",
    UNVERIFIED: "unverified sources are anything else",
}


def web_notice(kinds: Sequence[str]) -> str:
    """A fixed sentence about the web sources an answer used: how many of each kind, what the kinds mean, and to check
    the source. Empty when no web source was used."""
    counts = Counter(kinds)
    present = [k for k in (OFFICIAL, REFERENCE, UNVERIFIED) if counts[k]]
    if not present:
        return ""
    found = ", ".join(f"{counts[k]} {k}" for k in present)
    meaning = "; ".join(_MEANING[k] for k in present)
    return f"Found online: {found}. {meaning[0].upper()}{meaning[1:]}. Check the source before you rely on it."


def with_trust(sources: Sequence[Source]) -> list[Source]:
    """The sources with `trust` set on each web page that has none: a chat stored before labels existed is labelled
    from the page's host when it is shown again."""
    return [
        s.model_copy(update={"trust": web_trust(s.ref)}) if s.kind == "web" and s.trust is None else s for s in sources
    ]
