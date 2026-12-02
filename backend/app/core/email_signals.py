"""Pure email origin & auto-response classifiers (no DB/LLM/I/O).

Shared across ingestion, triage (`understand`), linking (`link`), drafting (`draft_scope`, `propose`, `rules`),
follow-up chasing (`followups`), and document filing (`documents`) so bounce, OOO, and `noreply@` detection never
diverges across stages.
"""

import re
from collections.abc import Mapping
from typing import Any

_AUTOMATED_LOCAL = re.compile(
    r"no[._-]?reply|do[._-]?not[._-]?reply|donotreply|mailer-daemon|postmaster|"
    r"geen[._-]?antwoord|niet[._-]?beantwoorden|bounce[s]?|auto[-_.]?confirm|"
    r"notifications?(?:[-_+.].*)?",
    re.IGNORECASE,
)
_AUTOMATED_DOMAIN = re.compile(r"^(?:bounce[s]?|noreply|no-reply)\.", re.IGNORECASE)

_BOUNCE_LOCAL = re.compile(r"^(?:mailer-daemon|postmaster)$", re.IGNORECASE)
_BOUNCE_SUBJECT = re.compile(
    r"^\s*(?:"
    r"delivery status notification\s*(?:\(failure\)|\(delay\)|:)?|"
    r"undeliverable\s*:|"
    r"mail delivery failed|"
    r"returned mail|"
    r"failure notice|"
    r"onbestelbaar\s*:|"
    r"bericht niet bezorgd|"
    r"delivery has failed"
    r")",
    re.IGNORECASE,
)
_BOUNCE_BODY = re.compile(
    r"delivery to the following recipient(?:s)? failed|permanent error|550\s+5\.1\.1|"
    r"diagnostic-code:\s*smtp|action:\s*failed|final-recipient:\s*rfc822|"
    r"the email account that you tried to reach does not exist",
    re.IGNORECASE,
)

_OOO_SUBJECT = re.compile(
    r"^\s*(?:"
    r"out of office|"
    r"automatic reply\s*:|"
    r"auto[\s-]?reply\s*:|"
    r"automatisch antwoord\s*:|"
    r"afwezigheidsassistent|"
    r"niet aanwezig|"
    r"abwesenheitsnotiz"
    r")",
    re.IGNORECASE,
)
_OOO_BODY = re.compile(
    r"\b(?:"
    r"out of (?:the )?office|"
    r"i am currently (?:away|out of the office|on (?:leave|holiday|vacation))|"
    r"ik ben (?:momenteel )?(?:afwezig|met vakantie|niet aanwezig)|"
    r"afwezig tot\b|"
    r"automatisch antwoord|"
    r"beperkt bereikbaar"
    r")\b",
    re.IGNORECASE,
)


def _local_and_domain(address: str) -> tuple[str, str]:
    clean = (address or "").strip().lower()
    if "<" in clean and ">" in clean:
        clean = clean.rsplit("<", 1)[-1].split(">", 1)[0].strip()
    local, at, domain = clean.rpartition("@")
    return (local, domain) if at else (clean, "")


def _header_from(meta: Mapping[str, Any] | None) -> str:
    if not meta or meta.get("forwarded_by"):
        return ""
    raw = meta.get("header_from")
    return str(raw) if isinstance(raw, str) else ""


def is_bounce_message(
    sender_identity: str = "",
    subject: str = "",
    text: str = "",
    meta: Mapping[str, Any] | None = None,
) -> bool:
    """True for delivery-status notifications (DSNs) and mailer-daemon bounces."""
    if meta and meta.get("forwarded_by"):
        return False
    if meta and meta.get("is_dsn") is True:
        return True
    eff_subject = subject or (str(meta.get("subject") or "") if meta else "")
    for addr in (sender_identity, _header_from(meta)):
        if addr:
            local, _ = _local_and_domain(addr)
            if _BOUNCE_LOCAL.match(local):
                return True
    if eff_subject and _BOUNCE_SUBJECT.match(eff_subject):
        return True
    if (
        meta
        and meta.get("return_path") == "<>"
        and (_BOUNCE_SUBJECT.search(eff_subject) or _BOUNCE_BODY.search(text[:2000]))
    ):
        return True
    return bool(
        text
        and _BOUNCE_BODY.search(text[:1500])
        and (
            "undeliver" in eff_subject.lower()
            or "delivery" in eff_subject.lower()
            or "mislukt" in eff_subject.lower()
            or "niet bezorgd" in eff_subject.lower()
        )
    )


def is_ooo_message(
    subject: str = "",
    text: str = "",
    meta: Mapping[str, Any] | None = None,
) -> bool:
    """True for out-of-office / vacation auto-replies (RFC headers or unambiguous OOO subject/opening)."""
    if meta and meta.get("forwarded_by"):
        return False
    if is_bounce_message("", subject, text, meta):
        return False
    if meta:
        auto_sub = str(meta.get("auto_submitted") or "").strip().lower()
        if auto_sub.startswith(("auto-replied", "auto-generated")):
            return True
        if str(meta.get("x_autoreply") or "").strip().lower() in ("yes", "true", "1"):
            return True
        if str(meta.get("x_autorespond") or "").strip():
            return True
        if str(meta.get("precedence") or "").strip().lower() == "auto_reply":
            return True
    eff_subject = subject or (str(meta.get("subject") or "") if meta else "")
    if eff_subject and _OOO_SUBJECT.match(eff_subject):
        return True
    head = (text or "")[:600]
    return bool(head and _OOO_BODY.search(head))


def is_automated_sender(sender_identity: str, meta: Mapping[str, Any] | None = None) -> bool:
    """True when sender or headers indicate a no-reply/automated mailbox that never gets a reply draft."""
    if meta and meta.get("forwarded_by"):
        return False
    for addr in (sender_identity, _header_from(meta)):
        if not addr:
            continue
        local, domain = _local_and_domain(addr)
        if _AUTOMATED_LOCAL.search(local) or (domain and _AUTOMATED_DOMAIN.match(domain)):
            return True
    if meta:
        if meta.get("is_dsn") is True:
            return True
        auto_sub = str(meta.get("auto_submitted") or "").strip().lower()
        if auto_sub and auto_sub != "no":
            return True
        prec = str(meta.get("precedence") or "").strip().lower()
        if prec in ("bulk", "auto_reply", "junk", "list"):
            return True
        if meta.get("return_path") == "<>":
            return True
    return False
