"""What the sender actually did with an approved action. "Approved" is not "sent": the dashboard asks here."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api.deps import get_engine
from app.api.v1.access import require_section
from app.api.v1.auth import Principal, require_session
from app.channels.dashboard import feed
from app.contracts import ActionType
from app.db.enums import SendStatus
from app.db.models import ActionRow, OwnerAccount, OwnerFeed, Send

router = APIRouter()


class Delivery(BaseModel):
    state: Literal["queued", "sent", "to_owner", "failed", "blocked"]  # to_owner: only Harjot has it
    reason: str | None = None
    target: str | None = None


def _owner_only(session: Session, company_id: UUID, action_type: ActionType, target: str) -> bool:
    """Contractor requests and notes, and draft-mode WhatsApp replies, are copy-ready text to the owner."""
    if action_type is not ActionType.reply_draft or target.startswith("owner:"):
        return True
    numbers = select(OwnerAccount.whatsapp_e164).where(OwnerAccount.company_id == company_id)
    return target in set(session.scalars(numbers))


def _read(session: Session, company_id: UUID, action_id: UUID, action_type: ActionType, version: int) -> Delivery:
    key = f"exec:{action_id}:{version}"
    send = session.scalar(select(Send).where(Send.company_id == company_id, Send.idempotency_key == key))
    if send is not None and send.status is SendStatus.sent:
        if _owner_only(session, company_id, action_type, send.target):
            return Delivery(state="to_owner")
        return Delivery(state="sent", target=send.target)
    if send is not None and send.status is SendStatus.failed:
        return Delivery(state="failed", reason=send.error, target=send.target)
    alert = session.scalar(
        select(OwnerFeed).where(
            OwnerFeed.company_id == company_id,
            OwnerFeed.idempotency_key == feed.stored_key(company_id, f"blocked:{key}"),
        )
    )
    if alert is not None:
        return Delivery(state="blocked", reason=str(alert.payload.get("text") or "Not sent."))
    return Delivery(state="queued", target=send.target if send is not None else None)


@router.get(
    "/actions/{action_id}/delivery",
    summary="Delivery state of an approved action",
    # Names an address: not for the dashboard-only profiles that may read the rest of this router (ADR 0012).
    dependencies=[Depends(require_section("inbox"))],
)
def action_delivery(
    action_id: UUID,
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
    version: Annotated[int, Query(ge=1)] = 1,
) -> Delivery:
    with Session(engine) as session:
        action_type = session.scalar(
            select(ActionRow.type).where(ActionRow.id == action_id, ActionRow.company_id == principal.company_id)
        )
        if action_type is None:
            raise HTTPException(status_code=404, detail="not found")
        return _read(session, principal.company_id, action_id, action_type, version)
