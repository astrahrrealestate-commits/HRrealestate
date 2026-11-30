"""Reference and ticket number extraction and verification against BRIXX and EstateOS cases."""

import re
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models import Case

log = get_logger(__name__)

_TICKET_REF_RE = re.compile(
    r"\b(?:ticket|werkbon|melding|work\s*order)\s*(?:(?:id|no|nr|nummer|#)[\s:]*|[:#]\s*)([a-zA-Z0-9_-]{2,25})\b"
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
        # Exclude purely alphabetic common short words if any slipped through
        if clean.lower() in {"for", "the", "and", "new", "all", "yes", "not", "urgent"}:
            continue
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            results.append(clean)
    return results


def verify_ticket_ref(session: Session, company_id: UUID, raw_ref: str) -> tuple[bool, str, str | None]:
    """Verify if a referenced ticket ID exists in BRIXX or EstateOS cases.

    Returns:
        (found, note_for_context, verified_brixx_ref_if_any)
    """
    clean_ref = raw_ref.strip().lstrip("#")
    num_part = clean_ref.upper().removeprefix("BRIXX-").removeprefix("BRIXX_").strip()

    # 1. Check brixx.tst_ticket if it's numeric
    if num_part.isdigit():
        tid = int(num_part)
        try:
            row = session.execute(
                text(
                    """
                    SELECT t.tst_ticketid, t.titel, t.dmticketstatus, t.datumgesloten
                    FROM brixx.tst_ticket t
                    WHERE t.company_id = :cid
                      AND t.tst_ticketid = :tid
                      AND coalesce(t.indverwijderd, 0) = 0
                      AND t._deleted_at IS NULL
                    LIMIT 1
                    """
                ),
                {"cid": company_id, "tid": tid},
            ).first()
            if row:
                closed = row.datumgesloten is not None or bool(
                    re.search(r"(afgehandeld|gesloten|afgerond|geannuleerd)", str(row.dmticketstatus or ""), re.I)
                )
                status_desc = "closed" if closed else (row.dmticketstatus or "open")
                title_desc = f" ({row.titel})" if row.titel else ""
                note = f"Referenced ticket #{clean_ref}: Found in BRIXX records [Status: {status_desc}{title_desc}]."
                return True, note, str(tid)
        except Exception as exc:
            log.debug("ticket_lookup.brixx_query_failed", ticket_id=tid, error=str(exc))

    # 2. Check cases table by brixx_ref
    case_row = session.execute(
        select(Case.id, Case.brixx_ref, Case.state, Case.summary)
        .where(
            Case.company_id == company_id,
            (Case.brixx_ref == clean_ref) | (Case.brixx_ref == num_part) | (Case.brixx_ref == f"BRIXX-{num_part}"),
        )
        .limit(1)
    ).first()
    if case_row:
        note = f"Referenced ticket #{clean_ref}: Found in property records [State: {case_row.state.value}]."
        return True, note, str(case_row.brixx_ref) if case_row.brixx_ref else None

    # 3. Not found
    note = f"Referenced ticket #{clean_ref}: NOT FOUND in maintenance records (invalid or unrecorded ticket number)."
    return False, note, None


def inspect_ticket_references(
    session: Session, company_id: UUID, text_content: str
) -> tuple[tuple[str, ...], str | None]:
    """Inspect all ticket/work order references in the text.

    Returns:
        (tuple_of_notes, first_verified_brixx_ref)
    """
    candidates = extract_ticket_candidates(text_content)
    if not candidates:
        return (), None

    notes: list[str] = []
    first_verified_ref: str | None = None
    for cand in candidates:
        found, note, verified_ref = verify_ticket_ref(session, company_id, cand)
        notes.append(note)
        if found and verified_ref and not first_verified_ref:
            first_verified_ref = verified_ref

    return tuple(notes), first_verified_ref
