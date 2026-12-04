"""Shared read/sanitization helpers for Sent, Drafts, and Spam inbox routes."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.channels.gmail.html_sanitize import normalize_message_whitespace
from app.contracts import Channel
from app.db.models import ChannelAccount


class CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True, alias_generator=to_camel)


def as_str_list(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(v).strip() for v in raw if v and str(v).strip()]
    if isinstance(raw, str) and raw.strip():
        return [raw.strip()]
    return []


def make_snippet(text: str, limit: int = 160) -> str:
    clean = normalize_message_whitespace(text or "").replace("\n", " ").strip()
    clean = " ".join(clean.split())
    if len(clean) <= limit:
        return clean
    return f"{clean[: limit - 1].rstrip()}…"


def company_gmail_addresses(session: Session, company_id: UUID) -> list[str]:
    rows = session.scalars(
        select(ChannelAccount.address)
        .where(ChannelAccount.company_id == company_id, ChannelAccount.channel == Channel.gmail)
        .order_by(ChannelAccount.created_at)
    ).all()
    return [str(addr).strip().lower() for addr in rows if addr and str(addr).strip()]
