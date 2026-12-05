"""Who an approved email goes to (ADR 0022). Read from the action row and the DB only.

`derive` is the usual rule (the case contact, or for a brand-new mail the directory address it was composed to).
Harjot may type another To in the send dialog (`owner_to`). When he did not, the dialog reports the address it
showed him (`shown_to`), and a different derived address sends nothing. The planner and the pre-claim gate both
come through here.
"""

from collections.abc import Callable

from sqlalchemy.orm import Session

from app.db.models import ActionRow
from app.sender.errors import SendBlockedError
from app.sender.recipient import canonical, composed_recipient, typed_email

NOT_AS_SHOWN = "the email would go to a different address than the one shown: type the To yourself"


def is_new_mail(action: ActionRow) -> bool:
    """Set by `compose_mail` only; no model schema has the field."""
    return (action.payload or {}).get("compose") is True


def is_forward(action: ActionRow) -> bool:
    """Set by the owner's Forward action in Inbox only; standalone email with explicit `owner_to`."""
    return (action.payload or {}).get("forward") is True


def forward_recipient(action: ActionRow) -> str:
    """Forwarded emails must always name an explicit owner-typed To address."""
    raw = (action.payload or {}).get("owner_to")
    if not raw or not str(raw).strip():
        raise SendBlockedError("forwarded email requires an explicit recipient address")
    return typed_email(raw)


def new_mail_contact(session: Session, action: ActionRow) -> str:
    return composed_recipient(session, action.company_id, action.case_id, (action.payload or {}).get("compose_to"))


def final_to(action: ActionRow, derive: Callable[[], str]) -> str:
    """The typed To, else the derived address, refused when the dialog showed someone else."""
    payload = action.payload or {}
    if payload.get("owner_to"):
        return typed_email(payload["owner_to"])
    derived = derive()
    shown = payload.get("shown_to")
    if shown and typed_email(shown) != canonical(derived):
        raise SendBlockedError(NOT_AS_SHOWN)
    return derived


def copy_list(action: ActionRow, key: str) -> tuple[str, ...]:
    """The owner's Cc or Bcc (`key`), each a valid address."""
    raw = (action.payload or {}).get(key) or ()
    return tuple(typed_email(item) for item in raw if str(item).strip())
