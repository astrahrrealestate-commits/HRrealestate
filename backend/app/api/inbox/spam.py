"""Spam API routes: inspect Gmail SPAM messages in isolation and rescue ("Not spam") or move to Trash."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.api.deps import get_engine, get_ingest_deps
from app.api.inbox.mailbox_helpers import CamelModel, company_gmail_addresses, make_snippet
from app.api.v1.access import require_section
from app.api.v1.auth import Principal, require_session
from app.api.v1.session_limits import decide_limit
from app.channels.gmail.google import GmailApiError
from app.channels.gmail.html_sanitize import sanitize_email_html
from app.channels.gmail.mime import parse_email
from app.channels.gmail.ports import GmailFolderMailbox
from app.core.errors import GmailNotConnectedError, NotFoundError, UnsafeConfigurationError
from app.core.logging import get_logger
from app.ingestion.process import IngestDeps

router = APIRouter()
log = get_logger(__name__)


class SpamItem(CamelModel):
    id: str
    thread_ref: str | None = None
    mailbox: str
    from_addr: str
    from_name: str | None = None
    to: list[str] = Field(default_factory=list)
    subject: str
    snippet: str
    body: str
    body_html: str | None = None
    received_at: str


class SpamListResponse(CamelModel):
    connected: bool
    can_modify: bool
    mailbox: str | None = None
    items: list[SpamItem] = Field(default_factory=list)
    next_page_token: str | None = None


class SpamActionRequest(BaseModel):
    mailbox: str | None = Field(default=None, max_length=320)


def _open_mailbox(
    engine: Engine, deps: IngestDeps, principal: Principal, requested_mailbox: str | None = None
) -> tuple[str, GmailFolderMailbox]:
    with Session(engine) as session:
        addresses = company_gmail_addresses(session, principal.company_id)
    if not addresses:
        raise HTTPException(status_code=409, detail="No Gmail mailbox connected for this company.")

    chosen = requested_mailbox.strip().lower() if requested_mailbox and requested_mailbox.strip() else addresses[0]
    if chosen not in addresses:
        raise HTTPException(status_code=404, detail="Mailbox not found for this company.")

    try:
        mailbox = deps.gmail_mailbox(chosen)
    except (GmailNotConnectedError, UnsafeConfigurationError) as exc:
        raise HTTPException(status_code=409, detail="Gmail is not connected.") from exc

    if not isinstance(mailbox, GmailFolderMailbox):
        raise HTTPException(status_code=501, detail="Mailbox adapter does not support folder operations.")
    return chosen, mailbox


@router.get(
    "/spam",
    response_model=SpamListResponse,
    summary="List Gmail Spam Messages (Isolated from Inbox & AI)",
    dependencies=[Depends(require_section("inbox"))],
)
def list_spam_messages(
    engine: Annotated[Engine, Depends(get_engine)],
    deps: Annotated[IngestDeps, Depends(get_ingest_deps)],
    principal: Annotated[Principal, Depends(require_session)],
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    page_token: Annotated[str | None, Query(max_length=200)] = None,
) -> SpamListResponse:
    with Session(engine) as session:
        addresses = company_gmail_addresses(session, principal.company_id)
    if not addresses:
        return SpamListResponse(connected=False, can_modify=False, items=[])

    chosen = addresses[0]
    try:
        mailbox = deps.gmail_mailbox(chosen)
    except (GmailNotConnectedError, UnsafeConfigurationError):
        return SpamListResponse(connected=False, can_modify=False, mailbox=chosen, items=[])

    if not isinstance(mailbox, GmailFolderMailbox):
        return SpamListResponse(connected=True, can_modify=False, mailbox=chosen, items=[])

    try:
        page = mailbox.list_spam(q=q, max_results=limit, page_token=page_token)
    except GmailApiError as exc:
        log.warning("spam.list_failed", mailbox=chosen, status=exc.status, error=str(exc))
        raise HTTPException(status_code=502, detail="Could not load Spam messages from Gmail.") from exc

    items: list[SpamItem] = []
    for mid in page.message_ids:
        try:
            gm = mailbox.get_message(mid)
        except NotFoundError:
            continue
        except GmailApiError as exc:
            log.warning("spam.get_message_failed", message_id=mid, error=str(exc))
            continue
        parsed = parse_email(gm.raw)
        body_text = parsed.text or ""
        body_html = (
            sanitize_email_html(parsed.html) if isinstance(parsed.html, str) and parsed.html.strip() else None
        )
        items.append(
            SpamItem(
                id=gm.id,
                thread_ref=gm.thread_id,
                mailbox=chosen,
                from_addr=parsed.from_addr or "Unknown sender",
                from_name=parsed.from_name,
                to=list(parsed.to),
                subject=parsed.subject or "(No subject)",
                snippet=make_snippet(body_text),
                body=body_text,
                body_html=body_html,
                received_at=gm.internal_date.isoformat(),
            )
        )

    return SpamListResponse(
        connected=True,
        can_modify=mailbox.can_modify_labels(),
        mailbox=chosen,
        items=items,
        next_page_token=page.next_page_token,
    )


@router.post(
    "/spam/{message_id}/not-spam",
    dependencies=[Depends(require_section("inbox")), Depends(decide_limit)],
    summary="Mark Spam Message as Not Spam and Move to Inbox",
)
def mark_not_spam(
    message_id: str,
    engine: Annotated[Engine, Depends(get_engine)],
    deps: Annotated[IngestDeps, Depends(get_ingest_deps)],
    principal: Annotated[Principal, Depends(require_session)],
    req: SpamActionRequest | None = None,
) -> dict[str, Any]:
    from app.api.inbox.routes import sync_gmail_accounts

    chosen, mailbox = _open_mailbox(engine, deps, principal, req.mailbox if req else None)
    try:
        mailbox.unmark_spam(message_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="Spam message not found.") from exc
    except GmailApiError as exc:
        status = 403 if exc.status == 403 else 502
        raise HTTPException(status_code=status, detail=str(exc)) from exc

    synced = 0
    try:
        synced = sync_gmail_accounts(deps, principal.company_id)
    except Exception as exc:
        log.warning("spam.rescue_sync_failed", mailbox=chosen, error=str(exc))
    return {"ok": True, "id": message_id, "mailbox": chosen, "synced": synced}


@router.post(
    "/spam/{message_id}/trash",
    dependencies=[Depends(require_section("inbox")), Depends(decide_limit)],
    summary="Move Spam Message to Gmail Trash",
)
def trash_spam_message(
    message_id: str,
    engine: Annotated[Engine, Depends(get_engine)],
    deps: Annotated[IngestDeps, Depends(get_ingest_deps)],
    principal: Annotated[Principal, Depends(require_session)],
    req: SpamActionRequest | None = None,
) -> dict[str, Any]:
    chosen, mailbox = _open_mailbox(engine, deps, principal, req.mailbox if req else None)
    try:
        mailbox.trash_spam(message_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="Spam message not found.") from exc
    except GmailApiError as exc:
        status = 403 if exc.status == 403 else 502
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    return {"ok": True, "id": message_id, "mailbox": chosen}
