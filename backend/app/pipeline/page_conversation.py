"""The messages of an open thread or case, as the Super Agent reads them (spec amendment 2026-10-22).

One query numbers the thread's (or case's) messages oldest first and keeps the first `FIRST` and the newest `NEWEST`;
the newest `LATEST_FULL` keep up to `MAX_LATEST_MESSAGE` characters, so the mail he has open can be answered about; one
more query names their attachments. Every query filters by `company_id` (invariant 4). Sender names, subjects and file
names are sender-chosen: after normalisation (so a look-alike cannot return as the real character) they lose the line's
field separators, as the text loses `|`. An email name is always shown with its whole address; a chat number never.
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.contracts import Channel
from app.db.models import AttachmentRow, CaseLink, MessageRow
from app.db.models.ingestion import not_chat_only
from app.llm.render import RAW_FACTOR, normalise
from app.pipeline.page_text import one_line, stamp

MAX_MESSAGES, FIRST, NEWEST = 30, 6, 24  # first 6 + newest 24 when a conversation is longer than 30
MAX_MESSAGE = 600
LATEST_FULL, MAX_LATEST_MESSAGE = 3, 3000
MAX_SENDER_NAME, MAX_SUBJECT, MAX_FILES, MAX_FILENAME, MAX_FILE_ROWS = 80, 150, 5, 80, 200
MAX_ADDRESS = 254  # never cut: a shortened address can read as another domain


@dataclass(frozen=True)
class MemoryMessage:
    seq: int  # position in the conversation, 1 = first message
    direction: str
    channel: str
    at: str
    text: str
    sender: str = ""  # inbound only
    subject: str = ""
    files: tuple[str, ...] = ()


@dataclass(frozen=True)
class Conversation:
    source: str  # "thread" or "case"
    total: int
    messages: tuple[MemoryMessage, ...]


def enum_value(value: object) -> str:
    return str(getattr(value, "value", value))


def _numbered() -> Select[Any]:
    return select(
        MessageRow.id, MessageRow.direction, MessageRow.channel, MessageRow.sent_at,
        func.substr(MessageRow.text, 1, RAW_FACTOR * MAX_LATEST_MESSAGE).label("text"),
        MessageRow.sender_identity, MessageRow.meta["from_name"].astext.label("from_name"),
        MessageRow.meta["contact_name"].astext.label("contact_name"),
        MessageRow.meta["subject"].astext.label("subject"),
        func.row_number().over(order_by=(MessageRow.sent_at, MessageRow.id)).label("seq"),
        func.count().over().label("total"),
    )  # fmt: skip


def _field(value: object, limit: int) -> str:
    """A sender-chosen value on a message line: one line, without the characters that separate or address fields.
    Normalised first, or a look-alike would turn into one of them afterwards."""
    return one_line(_unpiped(str(value or "")).replace("<", "").replace(">", ""), limit)


def _unpiped(value: str) -> str:
    return normalise(value).replace("|", "/")


def _sender(row: Any) -> str:
    if enum_value(row.direction) != "inbound":
        return ""
    if enum_value(row.channel) != Channel.gmail.value:
        return _field(row.contact_name, MAX_SENDER_NAME)
    name, address = _field(row.from_name, MAX_SENDER_NAME), _field(row.sender_identity, MAX_ADDRESS)
    return f"{name} <{address}>" if name else address


def _files(session: Session, company_id: UUID, ids: list[UUID]) -> dict[UUID, tuple[str, ...]]:
    query = (
        select(AttachmentRow.message_id, AttachmentRow.filename, AttachmentRow.mime_type)
        .where(
            AttachmentRow.company_id == company_id,
            AttachmentRow.message_id.in_(ids),
            AttachmentRow.filename.is_not(None),
        )
        .order_by(AttachmentRow.message_id, AttachmentRow.filename, AttachmentRow.id)
        .limit(MAX_FILE_ROWS)
    )
    found: dict[UUID, list[tuple[bool, str]]] = {}
    for row in session.execute(query).all():
        name = _field(row.filename, MAX_FILENAME).replace(",", ";")
        found.setdefault(row.message_id, []).append((str(row.mime_type).startswith("image/"), name))
    return {message_id: _named(files) for message_id, files in found.items()}


def _named(files: list[tuple[bool, str]]) -> tuple[str, ...]:
    """Documents before images (signature logos must not hide one); past `MAX_FILES` the rest are only counted."""
    names = [name for _, name in sorted(files, key=lambda file: file[0])]
    hidden = len(names) - MAX_FILES
    return (*names[:MAX_FILES], *((f"+{hidden} more",) if hidden > 0 else ()))


def _message(row: Any, total: int, files: tuple[str, ...]) -> MemoryMessage:
    cap = MAX_LATEST_MESSAGE if row.seq > total - LATEST_FULL else MAX_MESSAGE
    text = one_line(_unpiped(row.text or ""), cap)
    return MemoryMessage(
        row.seq, enum_value(row.direction), enum_value(row.channel), stamp(row.sent_at), text, _sender(row),
        _field(row.subject, MAX_SUBJECT), files,
    )  # fmt: skip


def _conversation(
    session: Session, company_id: UUID, source: str, numbered: Select[Any]
) -> tuple[Conversation | None, list[UUID]]:
    inner = numbered.subquery()
    keep = or_(inner.c.seq <= FIRST, inner.c.seq > inner.c.total - NEWEST)
    rows = session.execute(select(inner).where(keep).order_by(inner.c.seq).limit(MAX_MESSAGES)).all()
    if not rows:
        return None, []
    ids = [r.id for r in rows]
    files = _files(session, company_id, ids)
    total = int(rows[0].total)
    return Conversation(source, total, tuple(_message(r, total, files.get(r.id, ())) for r in rows)), ids


def thread_conversation(
    session: Session, company_id: UUID, channel: Channel, ref: str
) -> tuple[Conversation | None, list[UUID]]:
    """This thread's messages only (and their ids, to find the thread's case)."""
    thread_ref = func.coalesce(MessageRow.thread_ref, MessageRow.provider_msg_id)
    where = (MessageRow.company_id == company_id, MessageRow.channel == channel, thread_ref == ref, not_chat_only())
    return _conversation(session, company_id, "thread", _numbered().where(*where))


def case_conversation(session: Session, company_id: UUID, case_id: UUID) -> Conversation | None:
    """The messages linked to the case, on any channel."""
    link = (CaseLink.message_id == MessageRow.id) & (CaseLink.company_id == company_id)
    numbered = _numbered().join(CaseLink, link).where(MessageRow.company_id == company_id, CaseLink.case_id == case_id)
    return _conversation(session, company_id, "case", numbered)[0]
