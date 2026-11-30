"""Old mail the pipeline never analysed (imported history, a held reload) gets analysed when Harjot asks for a draft:
understood, then linked to a case. Both stages lock per message or person, so a run beside the pipeline writes once.
Chats-only messages (ADR 0015) and owner commands are never read."""

from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.contracts import Channel, Direction
from app.core.errors import EstateOSError
from app.core.logging import get_logger
from app.core.settings import Settings
from app.db.enums import PipelineStatus
from app.db.models import MessageRow, OwnerAccount, UnderstandingRow
from app.directory.identity import resolve_message_sender
from app.llm.calls import is_transient
from app.pipeline import case_repo
from app.pipeline.link import link_message
from app.pipeline.understand import understand_message

log = get_logger(__name__)


def _readable(session: Session, msg: MessageRow) -> bool:
    """Whether the case pipeline may read it: not chats-only (ADR 0015), not one of Harjot's own commands."""
    if msg.pipeline_status is PipelineStatus.skipped or msg.channel not in (Channel.gmail, Channel.whatsapp):
        return False
    owner = select(OwnerAccount.id).where(
        OwnerAccount.company_id == msg.company_id, OwnerAccount.whatsapp_e164 == msg.sender_identity
    )
    return msg.channel is not Channel.whatsapp or session.scalar(owner) is None


def _state(engine: Engine, company_id: UUID, message_id: UUID) -> tuple[Direction | None, bool, UUID | None]:
    """(direction, analysed, case) of this company's message; no direction when it is not theirs."""
    with Session(engine) as session:
        msg = session.get(MessageRow, message_id)
        if msg is None or msg.company_id != company_id or not _readable(session, msg):
            return None, False, None
        analysed = session.scalar(
            select(UnderstandingRow.id).where(
                UnderstandingRow.company_id == company_id, UnderstandingRow.message_id == message_id
            )
        )
        return msg.direction, analysed is not None, case_repo.case_of_message(session, company_id, message_id)


def _link(engine: Engine, settings: Settings, company_id: UUID, message_id: UUID) -> None:
    resolve_message_sender(engine, message_id)
    linked = link_message(engine, settings, message_id)
    if linked is None:
        return
    with Session(engine) as session, session.begin():
        msg = session.get(MessageRow, message_id)
        if msg is not None:
            case_repo.link_thread_outbound(session, company_id, linked.case_id, msg)


def ensure_case(engine: Engine, settings: Settings, company_id: UUID, message_id: UUID) -> UUID | None:
    """The message's case, analysing an incoming message first when that never happened. None when the message is
    not this company's, has no case and cannot get one, or the model could not read it."""
    direction, analysed, case_id = _state(engine, company_id, message_id)
    if direction is not Direction.inbound or (analysed and case_id is not None):
        return case_id
    try:
        if understand_message(engine, settings, message_id, record_failure=False) is None:
            return None
        if case_id is None:
            _link(engine, settings, company_id, message_id)
    except Exception as exc:
        if not (isinstance(exc, EstateOSError) or is_transient(exc)):
            raise
        log.warning("on_demand.analysis_failed", message_id=str(message_id), error_type=type(exc).__name__)
        return None
    return _state(engine, company_id, message_id)[2]
