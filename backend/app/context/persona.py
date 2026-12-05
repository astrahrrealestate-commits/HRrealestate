"""The owner's writing persona: a markdown file the proposer drafts in (one per company, editable from the dashboard).

The text is owner-authored but uploadable, so it reaches the model only inside a `<persona>` data block and can never
change the proposer's rules, recipients or approval step. A company with no persona gets the bundled file, stored on
first use; while it has not written its own, the stored copy follows that file. Every change bumps `version`; drafts
record the version they used.
"""

from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import Engine, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.contracts import ReplyDraftPayload, RequestContractorPayload
from app.core.errors import EstateOSError
from app.core.ids import new_id
from app.db.models import ActionRow, OwnerAccount, OwnerPersona
from app.llm.agents.proposer import MAX_PERSONA_CHARS, Persona

DEFAULT_PATH = Path(__file__).parent / "default_persona.md"
DEFAULT_NAME = "Harjot Singh"
CUSTOM_NAME = "Harjot (custom)"
MAX_SIGNATURE_CHARS = 1000


class InvalidPersonaError(EstateOSError):
    """The uploaded or edited persona is empty or too long."""


def _default_content() -> str:
    return DEFAULT_PATH.read_text(encoding="utf-8")


def _follow_bundled(session: Session, company_id: UUID) -> None:
    """A company still on the bundled persona follows the file, in its own short transaction so a long caller holds
    no lock on the row. Does nothing once the stored copy is current. A caller must not have updated the row in its own
    open transaction before this runs: the two would wait on each other."""
    content = _default_content()
    with Session(session.get_bind()) as own, own.begin():
        own.execute(
            update(OwnerPersona)
            .where(
                OwnerPersona.company_id == company_id,
                OwnerPersona.is_default.is_(True),
                or_(OwnerPersona.content != content, OwnerPersona.name != DEFAULT_NAME),
            )
            .values(content=content, name=DEFAULT_NAME, version=OwnerPersona.version + 1, updated_at=datetime.now(UTC))
        )


def _row(session: Session, company_id: UUID, *, lock: bool = False) -> OwnerPersona:
    """The company's row; created from the bundled file on first use (a concurrent first use inserts once)."""
    _follow_bundled(session, company_id)
    session.execute(
        insert(OwnerPersona)
        .values(
            id=new_id(),
            company_id=company_id,
            name=DEFAULT_NAME,
            filename=DEFAULT_PATH.name,
            content=_default_content(),
            is_default=True,
        )
        .on_conflict_do_nothing(index_elements=["company_id"])
    )
    query = select(OwnerPersona).where(OwnerPersona.company_id == company_id)
    return session.execute(query.with_for_update() if lock else query).scalar_one()


def get_persona_row(session: Session, company_id: UUID) -> OwnerPersona:
    """The company's persona row, created from the bundled mock on first use."""
    return _row(session, company_id)


def save_persona(
    session: Session, company_id: UUID, content: str, name: str | None = None, filename: str | None = None
) -> OwnerPersona:
    text = content.replace("\x00", "").strip()
    if not text:
        raise InvalidPersonaError("persona must not be empty")
    if len(text) > MAX_PERSONA_CHARS:
        raise InvalidPersonaError(f"persona must be at most {MAX_PERSONA_CHARS} characters")
    row = _row(session, company_id, lock=True)
    row.name = (name or "").strip()[:120] or (CUSTOM_NAME if row.is_default else row.name)
    row.content = text
    row.filename = (filename or "").strip()[:255] or row.filename
    row.is_default = False
    row.version += 1
    row.updated_at = datetime.now(UTC)
    session.flush()
    return row


def reset_persona(session: Session, company_id: UUID) -> OwnerPersona:
    row = _row(session, company_id, lock=True)
    row.content, row.name, row.filename = _default_content(), DEFAULT_NAME, DEFAULT_PATH.name
    row.is_default = True
    row.version += 1
    row.updated_at = datetime.now(UTC)
    session.flush()
    return row


def load_persona(engine: Engine, company_id: UUID) -> Persona:
    with Session(engine) as session, session.begin():
        row = _row(session, company_id)
        return Persona(row.name, row.version, row.content)


def stamp_persona(row: ActionRow, payload: object, persona: Persona | None) -> None:
    """Record the persona a tenant- or contractor-facing draft was written in (the dashboard shows it on the card)."""
    if persona is not None and isinstance(payload, ReplyDraftPayload | RequestContractorPayload):
        row.persona_name, row.persona_version = persona.name, persona.version


def suggested_signature(session: Session, company_id: UUID) -> str | None:
    """Default suggestion built from the owner's stored display name and phone number, if any."""
    account = session.scalars(
        select(OwnerAccount).where(OwnerAccount.company_id == company_id).order_by(OwnerAccount.created_at)
    ).first()
    if account is None:
        return None
    parts = [p.strip() for p in (account.display_name, account.whatsapp_e164) if p and p.strip()]
    return "\n".join(parts) if parts else None


def get_signature_settings(session: Session, company_id: UUID) -> tuple[str | None, bool, str | None]:
    """Return `(email_signature, signature_enabled, suggested_signature)` for `company_id`."""
    row = _row(session, company_id)
    return row.email_signature, bool(row.signature_enabled), suggested_signature(session, company_id)


def clean_signature(raw: object) -> str | None:
    """Normalise an owner-provided signature string, or None when empty."""
    if not isinstance(raw, str):
        return None
    lines = [ln.rstrip() for ln in raw.replace("\x00", "").replace("\r\n", "\n").split("\n")]
    text = "\n".join(lines).strip()
    return text[:MAX_SIGNATURE_CHARS] or None


def save_signature(
    session: Session, company_id: UUID, email_signature: str | None, signature_enabled: bool
) -> OwnerPersona:
    """Persist the company's configurable email signature and default on/off flag."""
    raw_clean = (email_signature or "").replace("\x00", "").strip()
    if len(raw_clean) > MAX_SIGNATURE_CHARS:
        raise InvalidPersonaError(f"signature must be at most {MAX_SIGNATURE_CHARS} characters")
    cleaned = clean_signature(raw_clean)
    row = _row(session, company_id, lock=True)
    row.email_signature = cleaned
    row.signature_enabled = bool(signature_enabled)
    row.updated_at = datetime.now(UTC)
    session.flush()
    return row
