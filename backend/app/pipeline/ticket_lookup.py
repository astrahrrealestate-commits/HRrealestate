"""Reference and ticket number extraction and verification against BRIXX and EstateOS cases."""

import re
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models import Case

log = get_logger(__name__)
MAX_REFERENCES = 5  # one mail listing thousands of numbers must not run thousands of queries

_TICKET_REF_RE = re.compile(
    r"\b(?:ticket|werkbon|melding|work\s*order)\s*(?:(?:id|nummer|no|nr)\b\.?[\s:#]*|[:#]\s*)"
    r"([a-zA-Z0-9_-]{2,25})\b"
    r"|\b(?:ticket|werkbon|melding|work\s*order)\s+([0-9]{3,15})\b"
    r"|\bBRIXX[-_ ]?([0-9]{2,15})\b",
    re.IGNORECASE,
)


def extract_ticket_candidates(text_content: str) -> list[str]:
    """Extract potential ticket/work order identifiers from message text."""
    if not text_content:
        return []
    seen: set[str] = set()
    results: list[str] = []
    for match in _TICKET_REF_RE.finditer(text_content):
        val = match.group(1) or match.group(2) or match.group(3)
        if not val:
            continue
        clean = val.strip().lstrip("#")
        # A reference has a digit in it: "melding nodig" or "ticket notification" is ordinary text.
        if any(c.isdigit() for c in clean) and clean.lower() not in seen:
            seen.add(clean.lower())
            results.append(clean)
    return results


def _number(ref: str) -> str:
    return ref.strip().lstrip("#").upper().removeprefix("BRIXX-").removeprefix("BRIXX_").strip()


def _brixx_status(session: Session, company_id: UUID, ticket_id: int) -> str | None:
    """The ticket's status in the BRIXX mirror, None when it has no such ticket. A savepoint keeps a failed query
    from aborting the caller's transaction."""
    with session.begin_nested():
        row = session.execute(
            text(
                """
                SELECT t.dmticketstatus, t.datumgesloten
                FROM brixx.tst_ticket t
                WHERE t.company_id = :cid
                  AND t.tst_ticketid = :tid
                  AND coalesce(t.indverwijderd, 0) = 0
                  AND t._deleted_at IS NULL
                LIMIT 1
                """
            ),
            {"cid": company_id, "tid": ticket_id},
        ).first()
    if row is None:
        return None
    closed = row.datumgesloten is not None or bool(
        re.search(r"(afgehandeld|gesloten|afgerond|geannuleerd)", str(row.dmticketstatus or ""), re.I)
    )
    return "closed" if closed else str(row.dmticketstatus or "open")


def _case_state(session: Session, company_id: UUID, ref: str) -> str | None:
    number = _number(ref)
    row = session.execute(
        select(Case.state)
        .where(Case.company_id == company_id, Case.brixx_ref.in_([ref, number, f"BRIXX-{number}"]))
        .limit(1)
    ).first()
    return str(row.state.value) if row else None


def verify_ticket_ref(session: Session, company_id: UUID, raw_ref: str, own_ref: str | None = None) -> str | None:
    """The note on a quoted ticket number; None when the lookup failed (never "not found" on a guess).

    Anyone can quote any number, so a status is given only for `own_ref`, this case's work order, and a ticket
    title (another tenant's name or address may be in it) is never given.
    """
    ref = raw_ref.strip().lstrip("#")
    number = _number(ref)
    try:
        status = _brixx_status(session, company_id, int(number)) if number.isdigit() else None
    except Exception as exc:
        log.warning("ticket_lookup.brixx_query_failed", error_type=type(exc).__name__)
        return None
    source = "BRIXX" if status is not None else "property"
    status = status if status is not None else _case_state(session, company_id, ref)
    if status is None:
        return f"Referenced ticket #{ref}: NOT FOUND in maintenance records (invalid or unrecorded ticket number)."
    if own_ref and _number(own_ref) == number:
        return f"Referenced ticket #{ref}: Found in {source} records [Status: {status}]."
    return (
        f"Referenced ticket #{ref}: exists in records but is not linked to this conversation. Do not confirm it or "
        "give its status; ask what it concerns and tell Harjot."
    )


def inspect_ticket_references(
    session: Session, company_id: UUID, text_content: str, *, own_ref: str | None = None
) -> tuple[tuple[str, ...], str | None]:
    """Notes on every ticket reference in the text, and `own_ref`'s number when the text quotes it. A quoted number
    never becomes the case's work order."""
    candidates = extract_ticket_candidates(text_content)[:MAX_REFERENCES]
    found = [verify_ticket_ref(session, company_id, c, own_ref) for c in candidates]
    own = _number(own_ref) if own_ref else None
    verified = own if own and any(_number(c) == own for c in candidates) else None
    return tuple(note for note in found if note), verified
