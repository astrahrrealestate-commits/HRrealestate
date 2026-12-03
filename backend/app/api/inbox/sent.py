"""Sent Mail API route: lists outbound Gmail messages and tags whether each was sent via EstateOS or Gmail."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel
from sqlalchemy import Engine, and_, select
from sqlalchemy.orm import Session

from app.api.deps import get_engine
from app.api.v1.access import require_section
from app.api.v1.auth import Principal, require_session
from app.channels.gmail.html_sanitize import normalize_message_whitespace, sanitize_email_html
from app.contracts import Channel, Direction
from app.db.enums import SendStatus
from app.db.models import CaseLink, MessageRow, Send

router = APIRouter()

SentSource = Literal["estateos", "gmail"]
SentSourceFilter = Literal["all", "estateos", "gmail"]


class _CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, alias_generator=to_camel)


class SentMailItem(_CamelModel):
    id: str
    provider_msg_id: str
    thread_ref: str | None = None
    case_id: str | None = None
    source: SentSource
    action_id: str | None = None
    from_addr: str
    to: list[str]
    cc: list[str]
    subject: str
    snippet: str
    body: str
    body_html: str | None = None
    sent_at: str


class SentMailCounts(BaseModel):
    all: int
    estateos: int
    gmail: int


class SentMailResponse(_CamelModel):
    items: list[SentMailItem]
    total: int
    counts: SentMailCounts
    has_more: bool


def _as_str_list(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(v).strip() for v in raw if v and str(v).strip()]
    if isinstance(raw, str) and raw.strip():
        return [raw.strip()]
    return []


def _make_snippet(text: str, limit: int = 160) -> str:
    clean = normalize_message_whitespace(text or "").replace("\n", " ").strip()
    clean = " ".join(clean.split())
    if len(clean) <= limit:
        return clean
    return f"{clean[: limit - 1].rstrip()}…"


def _matches_query(item: SentMailItem, query: str) -> bool:
    needle = query.lower()
    haystack = " ".join(
        [
            item.subject,
            item.from_addr,
            *item.to,
            *item.cc,
            item.body,
        ]
    ).lower()
    return needle in haystack


@router.get(
    "/sent",
    response_model=SentMailResponse,
    summary="List Sent Gmail Messages",
    dependencies=[Depends(require_section("inbox"))],
)
def list_sent_mail(
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
    source: Annotated[SentSourceFilter, Query()] = "all",
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SentMailResponse:
    """Return outbound Gmail messages with EstateOS vs direct-Gmail origin tagging."""
    query_text = q.strip() if q and q.strip() else None

    with Session(engine) as session:
        stmt = (
            select(MessageRow, Send.id, Send.action_id, CaseLink.case_id)
            .outerjoin(
                Send,
                and_(
                    Send.company_id == MessageRow.company_id,
                    Send.channel == Channel.gmail,
                    Send.status == SendStatus.sent,
                    Send.provider_ref == MessageRow.provider_msg_id,
                ),
            )
            .outerjoin(
                CaseLink,
                and_(
                    CaseLink.company_id == MessageRow.company_id,
                    CaseLink.message_id == MessageRow.id,
                ),
            )
            .where(
                MessageRow.company_id == principal.company_id,
                MessageRow.channel == Channel.gmail,
                MessageRow.direction == Direction.outbound,
            )
            .order_by(MessageRow.sent_at.desc(), MessageRow.created_at.desc())
        )
        rows = session.execute(stmt).all()

    seen_ids: set[str] = set()
    all_items: list[SentMailItem] = []
    for msg, send_id, action_id, case_id in rows:
        msg_id = str(msg.id)
        if msg_id in seen_ids:
            continue
        seen_ids.add(msg_id)
        meta = msg.meta if isinstance(msg.meta, dict) else {}
        is_estateos = send_id is not None or bool(meta.get("estateos_key"))
        body_html_raw = meta.get("body_html")
        body_html = (
            sanitize_email_html(body_html_raw)
            if isinstance(body_html_raw, str) and body_html_raw.strip()
            else None
        )
        body_text = msg.text or ""
        item = SentMailItem(
            id=msg_id,
            provider_msg_id=msg.provider_msg_id,
            thread_ref=msg.thread_ref,
            case_id=str(case_id) if case_id is not None else None,
            source="estateos" if is_estateos else "gmail",
            action_id=str(action_id) if action_id is not None else None,
            from_addr=str(meta.get("from") or msg.sender_identity or ""),
            to=_as_str_list(meta.get("to")),
            cc=_as_str_list(meta.get("cc")),
            subject=str(meta.get("subject") or "(No subject)"),
            snippet=_make_snippet(body_text),
            body=body_text,
            body_html=body_html,
            sent_at=msg.sent_at.isoformat(),
        )
        if query_text and not _matches_query(item, query_text):
            continue
        all_items.append(item)

    estateos_count = sum(1 for item in all_items if item.source == "estateos")
    gmail_count = len(all_items) - estateos_count
    counts = SentMailCounts(all=len(all_items), estateos=estateos_count, gmail=gmail_count)

    filtered = all_items if source == "all" else [item for item in all_items if item.source == source]
    page = filtered[offset : offset + limit]
    return SentMailResponse(
        items=page,
        total=len(filtered),
        counts=counts,
        has_more=offset + len(page) < len(filtered),
    )
