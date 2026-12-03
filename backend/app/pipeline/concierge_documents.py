"""Document intents of the concierge plan (M10): find documents, answer from them. Read-only, company-scoped.

Titles, snippets and quotes come from documents written by tenants and contractors: they are shown as data, with
links, e-mail addresses and IBANs removed, and never become instructions.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import PlanStep
from app.core.errors import BudgetExceededError
from app.db.models import DocumentRow
from app.pipeline.concierge_base import NEED_DETAIL, Ctx, StepResult, failed
from app.pipeline.concierge_sanitize import normalise_query, sanitize
from app.pipeline.document_qa import answer_from_documents, case_scope, strip_risky
from app.pipeline.document_search import DRIVE_URL, DocFilter, search_documents
from app.pipeline.owner_commands import LIMIT_ANSWER

MAX_DOCS = 8
SNIPPET = 200


def find_document(ctx: Ctx, step: PlanStep) -> StepResult:
    query = normalise_query(step.text or "")
    if not query:
        return failed(step, NEED_DETAIL)
    with Session(ctx.engine) as session:
        scope = case_scope(session, ctx.company_id, step.case_id) if step.case_id else ()
        if step.case_id and not scope:  # an unknown case must never widen the search to the whole company
            return StepResult(step.intent, True, "No documents match that.", {"documents": []}, None)
        hits = search_documents(session, ctx.company_id, query, DocFilter(any_link=scope), MAX_DOCS, match="any")
    rows = [
        {
            "document_id": str(h.document_id),
            "title": sanitize(h.title),
            "doc_type": h.doc_type,
            "document_date": h.document_date.isoformat() if h.document_date else None,
            "status": h.status.value,
            "snippet": strip_risky(" ".join((h.snippet or "").split()))[:SNIPPET] or None,
            "drive_url": h.drive_url,
            "suspicious": h.suspicious,
        }
        for h in hits
    ]
    if not rows:
        return StepResult(step.intent, True, "No documents match that.", {"documents": []}, None)
    listing = "; ".join(f"{r['title']} ({r['doc_type']}, {r['document_date'] or 'undated'})" for r in rows)
    return StepResult(step.intent, True, f"Found {len(rows)} document(s): {listing}.", {"documents": rows}, None)


def read_document(ctx: Ctx, step: PlanStep) -> StepResult:
    """The owner's own message is the question (augmented by `step.text` for short follow-ups like 'check again')."""
    question = (ctx.question or "").strip()
    step_text = (step.text or "").strip()
    if step_text and len(question.split()) <= 4 and step_text.lower() not in question.lower():
        question = f"{step_text} ({question})" if question else step_text
    try:
        result = answer_from_documents(ctx.engine, ctx.settings, ctx.company_id, question, step.case_id)
    except BudgetExceededError:
        return StepResult(step.intent, False, LIMIT_ANSWER, None, None)
    drive = _drive_files(ctx, {q.document_id for q in result.quotes})
    data = {
        "found": result.found, "route": result.route, **result.data,
        "quotes": [
            {"document_id": str(q.document_id), "title": sanitize(q.title), "text": strip_risky(q.text),
             "pages": list(q.pages), "drive_url": drive.get(q.document_id)}
            for q in result.quotes
        ],
    }  # fmt: skip
    return StepResult(step.intent, result.found, result.text, data, None)


def _drive_files(ctx: Ctx, ids: set[UUID]) -> dict[UUID, str]:
    """The Drive link of each quoted file that is in Drive, so an answer can offer to open it."""
    if not ids:
        return {}
    with Session(ctx.engine) as session:
        rows = session.execute(
            select(DocumentRow.id, DocumentRow.drive_file_id).where(
                DocumentRow.company_id == ctx.company_id, DocumentRow.id.in_(ids)
            )
        ).all()
    return {doc_id: DRIVE_URL.format(file_id) for doc_id, file_id in rows if file_id}
