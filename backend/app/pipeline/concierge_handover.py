"""What one plan step hands to a later one (ADR 0027): the case ids in its rows, read again from the company's own
tables. An id that is not the company's is dropped, so a result can never widen what a step may touch."""

from collections.abc import Iterable, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.enums import DocLinkKind
from app.db.models import Case, CaseLink, DocumentLink, DocumentRow, MessageRow
from app.pipeline.concierge_base import StepResult

_CASE_ROWS = ("tasks", "waits", "promises", "rows")


def produced_cases(session: Session, company_id: UUID, result: StepResult) -> list[UUID]:
    """The cases the result is about, newest first where its rows say when."""
    data = result.data or {}
    found = _uuids([data.get("case_id")])
    found += _message_cases(session, company_id, _column(data, ("messages",), "message_id"))
    found += _document_cases(session, company_id, _column(data, ("documents", "quotes"), "document_id"))
    found += _column(data, _CASE_ROWS, "case_id")
    if not found:
        return []
    own = set(session.scalars(select(Case.id).where(Case.company_id == company_id, Case.id.in_(found))))
    return [c for c in dict.fromkeys(found) if c in own]


def _uuids(values: Iterable[Any]) -> list[UUID]:
    parsed = []
    for value in values:
        try:
            parsed.append(UUID(str(value)))
        except ValueError:
            continue
    return parsed


def _column(data: dict[str, Any], keys: Sequence[str], column: str) -> list[UUID]:
    rows = [row for key in keys for row in data.get(key) or [] if isinstance(row, dict)]
    return _uuids(row.get(column) for row in rows)


def _message_cases(session: Session, company_id: UUID, message_ids: list[UUID]) -> list[UUID]:
    if not message_ids:
        return []
    query = (
        select(CaseLink.case_id)
        .join(MessageRow, MessageRow.id == CaseLink.message_id)
        .where(CaseLink.company_id == company_id, MessageRow.company_id == company_id, MessageRow.id.in_(message_ids))
        .order_by(MessageRow.sent_at.desc(), MessageRow.id.desc())
    )
    return list(session.scalars(query))


def _document_cases(session: Session, company_id: UUID, document_ids: list[UUID]) -> list[UUID]:
    if not document_ids:
        return []
    query = (
        select(DocumentLink.ref_id)
        .join(DocumentRow, DocumentRow.id == DocumentLink.document_id)
        .where(
            DocumentLink.company_id == company_id,
            DocumentRow.company_id == company_id,
            DocumentLink.kind == DocLinkKind.case,
            DocumentLink.document_id.in_(document_ids),
        )
        .order_by(DocumentRow.document_date.desc().nulls_last(), DocumentRow.id.desc())
    )
    return list(session.scalars(query))
