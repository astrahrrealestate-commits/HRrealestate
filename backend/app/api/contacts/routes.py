"""Contacts Live Communications REST API Routes.

Connects the Contacts profile view directly to live Gmail & WhatsApp message streams,
agent understanding classifications, and bidirectional WhatsApp dispatch.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import Engine, or_, select
from sqlalchemy.orm import Session

from app.api import on_demand
from app.api.deps import get_engine, get_settings_dep
from app.api.v1.access import require_section
from app.api.v1.auth import Principal, require_session
from app.api.v1.session_limits import draft_limit
from app.context.message_origin import company_own_addresses, reply_all_cc
from app.context.shown_sender import saved_names, shown_sender_name
from app.contracts import ActionType, Channel, Direction
from app.core.logging import get_logger
from app.core.settings import Settings
from app.db.enums import ActionStatus, ApprovalStatus
from app.db.models import ActionRow, Approval, Case, CaseLink, ChannelIdentity, MessageRow, Person, UnderstandingRow
from app.db.models.ingestion import not_chat_only
from app.pipeline import enhance

router = APIRouter(prefix="/api/contacts", tags=["contacts"], dependencies=[Depends(require_section("contacts"))])
log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Request & Response Schemas
# ---------------------------------------------------------------------------


class DraftVariantItem(BaseModel):
    id: str
    label: str
    body: str


class SendWhatsAppMessageRequest(BaseModel):
    """Payload to dispatch an outbound WhatsApp message to a contact."""

    text: str = Field(min_length=1, max_length=4096, description="Message body to send")


class GenerateDraftsRequest(BaseModel):
    guidance: str | None = Field(
        default=None, max_length=600, description="Optional extra guidance for the draft agent"
    )


class EnhanceContactDraftRequest(BaseModel):
    instruction: str = Field(default="", max_length=600, description="Instruction for refining or auto-drafting")
    current_text: str = Field(default="", max_length=8000, description="Existing draft text to improve")


class EnhanceContactDraftResponse(BaseModel):
    ok: bool
    enhanced_text: str = ""
    variants: list[str] = Field(default_factory=list)
    sources_used: list[str] = Field(default_factory=list)
    problem: str | None = None


class GenerateDraftsResponse(BaseModel):
    message_id: str
    case_id: str | None = None
    approval_id: str | None = None
    drafts: list[DraftVariantItem]


class SendEmailReplyRequest(BaseModel):
    subject: str = Field(min_length=1, description="Reply subject line")
    body: str = Field(min_length=1, description="Email body to send")
    choice: str = Field(default="d1", description="Draft choice d1, d2, or d3")


class SendEmailReplyResponse(BaseModel):
    success: bool
    message_id: str
    thread_ref: str | None = None
    subject: str
    sent_at: str


class ContactEmailItemResponse(BaseModel):
    id: str
    threadRef: str | None = None
    caseId: str | None = None
    approvalId: str | None = None
    sender: str
    senderEmail: str
    to: list[str] = Field(default_factory=list)
    cc: list[str] = Field(default_factory=list)
    replyAllCc: list[str] = Field(default_factory=list)
    subject: str
    snippet: str
    body: str
    date: str
    time: str
    isUnread: bool = False
    hasAttachments: bool = False
    isHistorical: bool = False
    category: str | None = None
    starred: bool = False
    draftVariants: list[DraftVariantItem] = []


class ContactWhatsAppMessageResponse(BaseModel):
    id: str
    sender: str  # "tenant" | "owner"
    text: str
    time: str
    date: str
    status: str = "read"


class ContactCommunicationsResponse(BaseModel):
    contact_id: str
    email: str | None = None
    phone: str | None = None
    emails: list[ContactEmailItemResponse]
    whatsapp_messages: list[ContactWhatsAppMessageResponse]
    suggested_whatsapp_drafts: list[DraftVariantItem] = []
    source: str = Field(default="live_db", description="live_db | seeded_fallback")


# ---------------------------------------------------------------------------
# API Endpoints
# ---------------------------------------------------------------------------


def _action_to_draft_variants(action: ActionRow | None, labels: list[str]) -> list[DraftVariantItem]:
    if not action or not action.payload or not isinstance(action.payload, dict):
        return []
    variants = action.payload.get("body_variants") or []
    if not variants and action.payload.get("text"):
        variants = [action.payload["text"]]
    elif not variants and action.payload.get("body"):
        variants = [action.payload["body"]]
    return [
        DraftVariantItem(
            id=f"d{i + 1}",
            label=labels[i] if i < len(labels) else f"Option {i + 1}",
            body=str(v).strip(),
        )
        for i, v in enumerate(variants[:3])
        if str(v).strip()
    ]


@router.get(
    "/{contact_id}/communications",
    response_model=ContactCommunicationsResponse,
    summary="Get Contact Communications",
    description=(
        "Fetches live Gmail threads and WhatsApp message streams for a given contact, "
        "with agent understanding categories."
    ),
)
def get_contact_communications(
    contact_id: str,
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
    email: str | None = Query(default=None, description="Optional email address to match"),
    phone: str | None = Query(default=None, description="Optional phone number to match"),
) -> ContactCommunicationsResponse:
    """Queries the signed-in company's MessageRows matching the contact's email or phone."""
    company_id = principal.company_id
    matched_person: Person | None = None
    target_emails: set[str] = set()
    target_phones: set[str] = set()

    if email:
        target_emails.add(email.lower().strip())
    if phone:
        target_phones.add(phone.strip().replace(" ", ""))

    # 1. Inspect DB for matching Person
    with Session(engine) as session:
        try:
            # Check UUID
            p_uuid = UUID(contact_id)
            matched_person = session.scalars(
                select(Person).where(Person.id == p_uuid, Person.company_id == company_id)
            ).first()
        except ValueError:
            pass

        if not matched_person and (target_emails or target_phones):
            ident_match = (
                session.query(ChannelIdentity)
                .filter(
                    ChannelIdentity.company_id == company_id,
                    ChannelIdentity.identity.in_(list(target_emails | target_phones)),
                )
                .first()
            )
            if ident_match:
                matched_person = session.scalars(
                    select(Person).where(Person.id == ident_match.person_id, Person.company_id == company_id)
                ).first()

        if matched_person:
            person_idents = (
                session.query(ChannelIdentity)
                .filter(
                    ChannelIdentity.company_id == company_id,
                    ChannelIdentity.person_id == matched_person.id,
                    ChannelIdentity.valid_to.is_(None),
                )
                .all()
            )
            for pi in person_idents:
                if pi.channel == Channel.gmail:
                    target_emails.add(pi.identity.lower().strip())
                elif pi.channel == Channel.whatsapp:
                    target_phones.add(pi.identity.strip().replace(" ", ""))

        # 2. Query MessageRow matching person_id, sender_identity, linked cases, or shared thread_refs
        identities = list(target_emails | target_phones)
        filter_conds = []
        if matched_person:
            filter_conds.append(MessageRow.person_id == matched_person.id)
            filter_conds.append(
                MessageRow.id.in_(
                    select(CaseLink.message_id)
                    .join(Case, Case.id == CaseLink.case_id)
                    .where(Case.company_id == company_id, Case.primary_person_id == matched_person.id)
                )
            )
        if identities:
            filter_conds.append(MessageRow.sender_identity.in_(identities))

        live_messages: list[MessageRow] = []
        if filter_conds:
            # Also capture full conversation threads (including manager outbound replies)
            matched_threads = session.scalars(
                select(MessageRow.thread_ref)
                .where(
                    MessageRow.company_id == company_id,
                    or_(*filter_conds),
                    MessageRow.thread_ref.is_not(None),
                    not_chat_only(),
                )
                .distinct()
            ).all()

            final_conds = list(filter_conds)
            valid_threads = [t for t in matched_threads if t]
            if valid_threads:
                final_conds.append(MessageRow.thread_ref.in_(valid_threads))

            live_messages = (
                session.query(MessageRow)
                .filter(MessageRow.company_id == company_id, or_(*final_conds), not_chat_only())
                .order_by(MessageRow.sent_at.desc())
                .limit(50)
                .all()
            )

        if live_messages:
            # Map messages and extract understanding categories + pre-staged AI reply drafts
            mapped_emails: list[ContactEmailItemResponse] = []
            mapped_whatsapp: list[ContactWhatsAppMessageResponse] = []

            msg_ids = [m.id for m in live_messages]
            names = saved_names(session, company_id, live_messages)
            candidate_draft_actions = session.scalars(
                select(ActionRow)
                .where(
                    ActionRow.company_id == company_id,
                    ActionRow.type == ActionType.reply_draft,
                    ActionRow.status == ActionStatus.pending_approval,
                    ActionRow.context_ref.overlap(msg_ids),
                )
                .order_by(ActionRow.created_at.desc())
            ).all()

            def _find_reply_action(msg_id: UUID) -> ActionRow | None:
                """This message's draft still waiting for approval; never a decided one or another message's."""
                return next((a for a in candidate_draft_actions if msg_id in (a.context_ref or [])), None)

            case_id_by_msg: dict[UUID, UUID] = {}
            for m_id, c_id in session.execute(
                select(CaseLink.message_id, CaseLink.case_id)
                .where(CaseLink.company_id == company_id, CaseLink.message_id.in_(msg_ids))
                .order_by(CaseLink.created_at.desc())
            ).all():
                case_id_by_msg.setdefault(m_id, c_id)

            approval_id_by_action: dict[UUID, UUID] = {}
            action_ids = [a.id for a in candidate_draft_actions]
            if action_ids:
                for a_id, ap_id in session.execute(
                    select(Approval.action_id, Approval.id)
                    .where(
                        Approval.company_id == company_id,
                        Approval.action_id.in_(action_ids),
                        Approval.status == ApprovalStatus.pending,
                    )
                    .order_by(Approval.created_at.desc())
                ).all():
                    approval_id_by_action.setdefault(a_id, ap_id)

            own_addrs = company_own_addresses(session, company_id)

            email_labels = [
                "Option 1: Direct Confirmation",
                "Option 2: Clarification / Extra Details",
                "Option 3: Schedule Visit / Appointment",
            ]
            wa_labels = [
                "Option 1: Direct Confirmation",
                "Option 2: Clarification / Extra Details",
                "Option 3: Time Slot Proposal",
            ]

            und_by_msg: dict[UUID, UnderstandingRow] = {
                u.message_id: u
                for u in session.scalars(
                    select(UnderstandingRow).where(
                        UnderstandingRow.company_id == company_id,
                        UnderstandingRow.message_id.in_(msg_ids),
                    )
                ).all()
            }

            for msg in live_messages:
                sent_time_str = msg.sent_at.strftime("%H:%M") if msg.sent_at else "12:00"
                sent_date_str = msg.sent_at.strftime("%d %b %Y") if msg.sent_at else "Today"

                category: str | None = None
                und = und_by_msg.get(msg.id)
                if und and und.category:
                    category = und.category.value if hasattr(und.category, "value") else str(und.category)

                meta_subject = msg.meta.get("subject") if isinstance(msg.meta, dict) else None
                msg_subj = (
                    (str(meta_subject).strip() if meta_subject else None)
                    or getattr(msg, "subject", None)
                    or "(No Subject)"
                )
                msg_body = msg.text or ""

                if msg.channel == Channel.gmail:
                    reply_action = _find_reply_action(msg.id) if msg.direction == Direction.inbound else None
                    email_drafts = _action_to_draft_variants(reply_action, email_labels)
                    m_meta = msg.meta if isinstance(msg.meta, dict) else {}
                    meta_to = m_meta.get("to")
                    raw_to = meta_to if isinstance(meta_to, list) else []
                    to_list = [str(x).strip() for x in raw_to if str(x).strip()]
                    if not to_list and msg.direction == Direction.inbound and isinstance(m_meta.get("mailbox"), str):
                        to_list = [m_meta["mailbox"].strip()]
                    meta_cc = m_meta.get("cc")
                    raw_cc = meta_cc if isinstance(meta_cc, list) else []
                    cc_list = [str(x).strip() for x in raw_cc if str(x).strip()]
                    primary_to = (
                        (msg.sender_identity or "")
                        if msg.direction == Direction.inbound
                        else (to_list[0] if to_list else "")
                    )
                    linked_case_id = case_id_by_msg.get(msg.id) or (reply_action.case_id if reply_action else None)
                    pending_appr_id = approval_id_by_action.get(reply_action.id) if reply_action else None
                    mapped_emails.append(
                        ContactEmailItemResponse(
                            id=str(msg.id),
                            threadRef=msg.thread_ref,
                            caseId=str(linked_case_id) if linked_case_id else None,
                            approvalId=str(pending_appr_id) if pending_appr_id else None,
                            sender=shown_sender_name(msg, names.get(msg.id))
                            if msg.direction == Direction.inbound
                            else msg.sender_identity,
                            senderEmail=msg.sender_identity or "",
                            to=to_list,
                            cc=cc_list,
                            replyAllCc=reply_all_cc(to_list, cc_list, primary_to, own_addrs),
                            subject=msg_subj,
                            snippet=msg_body[:120],
                            body=msg_body,
                            date=sent_date_str,
                            time=sent_time_str,
                            isUnread=msg.direction == Direction.inbound,
                            hasAttachments=False,
                            category=category or "admin",
                            draftVariants=email_drafts,
                        )
                    )
                elif msg.channel == Channel.whatsapp:
                    is_owner = msg.direction == Direction.outbound
                    mapped_whatsapp.append(
                        ContactWhatsAppMessageResponse(
                            id=str(msg.id),
                            sender="owner" if is_owner else "tenant",
                            text=msg_body,
                            time=sent_time_str,
                            date=sent_date_str,
                            status="read",
                        )
                    )

            # Look for existing AI reply drafts for the latest inbound WhatsApp message
            suggested_wa_drafts: list[DraftVariantItem] = []
            latest_inbound_wa = next(
                (m for m in live_messages if m.channel == Channel.whatsapp and m.direction == Direction.inbound), None
            )
            if latest_inbound_wa:
                suggested_wa_drafts = _action_to_draft_variants(_find_reply_action(latest_inbound_wa.id), wa_labels)

            return ContactCommunicationsResponse(
                contact_id=contact_id,
                email=next(iter(target_emails), None),
                phone=next(iter(target_phones), None),
                emails=mapped_emails,
                whatsapp_messages=mapped_whatsapp,
                suggested_whatsapp_drafts=suggested_wa_drafts,
                source="live_db",
            )

    # 3. No messages found in DB for this contact -> return clean empty response (no seed fallback)
    return ContactCommunicationsResponse(
        contact_id=contact_id,
        email=next(iter(target_emails), email),
        phone=next(iter(target_phones), phone),
        emails=[],
        whatsapp_messages=[],
        suggested_whatsapp_drafts=[],
        source="live_db",
    )


NO_DIRECT_SEND = (
    "Direct sends are not available from the contacts page. Type WhatsApp messages on the Chats page; to send a "
    "drafted reply, approve it in the inbox."
)


@router.post(
    "/{contact_id}/whatsapp/send",
    response_model=ContactWhatsAppMessageResponse,
    summary="Send WhatsApp Message to Contact (not available)",
    description="Refused: messages leave EstateOS only as approved drafts, through the sender.",
)
def send_contact_whatsapp(contact_id: str, payload: SendWhatsAppMessageRequest) -> ContactWhatsAppMessageResponse:
    """Never records or reports a send that did not happen (CLAUDE.md invariant 5: only app/sender sends)."""
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=NO_DIRECT_SEND)


def _is_uuid(val: str) -> bool:
    try:
        UUID(val)
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def _waiting_variants(engine: Engine, company_id: UUID, message_id: UUID) -> list[str]:
    """The draft still waiting for approval; a decided or replaced one is history, never offered again."""
    with Session(engine) as session:
        action = session.scalars(
            select(ActionRow)
            .where(
                ActionRow.company_id == company_id,
                ActionRow.context_ref.contains([message_id]),
                ActionRow.type == ActionType.reply_draft,
                ActionRow.status == ActionStatus.pending_approval,
            )
            .order_by(ActionRow.created_at.desc())
        ).first()
        return list((action.payload or {}).get("body_variants") or []) if action else []


def _is_incoming(engine: Engine, company_id: UUID, message_id: UUID) -> bool:
    """Our own sent mail is not answered: enhancing it would draft for another message under its id."""
    with Session(engine) as session:
        query = select(MessageRow.id).where(
            MessageRow.company_id == company_id,
            MessageRow.id == message_id,
            MessageRow.direction == Direction.inbound,
        )
        return session.scalar(query) is not None


def _drafted_variants(
    engine: Engine, settings: Settings, company_id: UUID, case_id: UUID, message_id: UUID, guidance: str | None
) -> list[str]:
    try:
        res = enhance.enhance_draft(
            engine, settings, company_id, case_id, instruction=guidance or "", message_id=message_id
        )
    except Exception as exc:
        log.warning("contacts.draft_failed", error_type=type(exc).__name__, message_id=str(message_id))
        return []
    return list(res.variants) if res.ok else []


def _items(variants: list[str], labels: list[str]) -> list[DraftVariantItem]:
    return [DraftVariantItem(id=f"d{i + 1}", label=labels[i], body=v.strip()) for i, v in enumerate(variants[:3])]


@router.post(
    "/{contact_id}/messages/{message_id}/generate-drafts",
    dependencies=[Depends(draft_limit)],
    response_model=GenerateDraftsResponse,
    summary="Generate 3 AI Draft Variants for an Email",
    description="Invokes the Proposer Agent to generate 3 context-aware reply variants for a specific email message.",
)
def generate_email_drafts(
    contact_id: str,
    message_id: str,
    payload: GenerateDraftsRequest,
    engine: Annotated[Engine, Depends(get_engine)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    principal: Annotated[Principal, Depends(require_session)],
) -> GenerateDraftsResponse:
    """Produces 3 distinct reply drafts: checks existing pipeline ActionRow first, or invokes live Proposer agent."""
    labels = [
        "Option 1: Direct Confirmation",
        "Option 2: Clarification / Extra Details",
        "Option 3: Schedule Visit / Appointment",
    ]

    if _is_uuid(message_id):
        msg_uuid = UUID(message_id)
        company_id = principal.company_id
        resolved_case_id: UUID | None = None
        variants = [] if payload.guidance else _waiting_variants(engine, company_id, msg_uuid)
        if not variants and _is_incoming(engine, company_id, msg_uuid):
            resolved_case_id = on_demand.ensure_case(engine, settings, company_id, msg_uuid)
            if resolved_case_id is not None:
                variants = _drafted_variants(engine, settings, company_id, resolved_case_id, msg_uuid, payload.guidance)
        if variants:
            with Session(engine) as session:
                link_case = resolved_case_id or session.scalar(
                    select(CaseLink.case_id)
                    .where(CaseLink.company_id == company_id, CaseLink.message_id == msg_uuid)
                    .order_by(CaseLink.created_at.desc())
                    .limit(1)
                )
                pending_appr = session.scalar(
                    select(Approval.id)
                    .join(ActionRow, ActionRow.id == Approval.action_id)
                    .where(
                        Approval.company_id == company_id,
                        Approval.status == ApprovalStatus.pending,
                        ActionRow.company_id == company_id,
                        ActionRow.type == ActionType.reply_draft,
                        ActionRow.context_ref.contains([msg_uuid]),
                    )
                    .order_by(Approval.created_at.desc())
                    .limit(1)
                )
            return GenerateDraftsResponse(
                message_id=message_id,
                case_id=str(link_case) if link_case else None,
                approval_id=str(pending_appr) if pending_appr else None,
                drafts=_items(variants, labels),
            )

    # 4. No usable draft (unlinked message, model error, or only generic drafts): offer none. A canned reply would be
    # exactly the empty acknowledgement Harjot's drafting standard forbids; the screen offers "Draft with Astra".
    return GenerateDraftsResponse(message_id=message_id, drafts=[])


@router.post(
    "/{contact_id}/messages/{message_id}/ensure-case",
    summary="Resolve or Create Case for a Contact Email",
    description=(
        "Returns the case_id linked to a contact email message (creating one if needed) "
        "so replies go through the sender."
    ),
)
def ensure_email_case(
    contact_id: str,
    message_id: str,
    engine: Annotated[Engine, Depends(get_engine)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    principal: Annotated[Principal, Depends(require_session)],
) -> dict[str, str | None]:
    if not _is_uuid(message_id):
        raise HTTPException(status_code=400, detail="Invalid message ID")
    msg_uuid = UUID(message_id)
    company_id = principal.company_id
    with Session(engine) as session:
        existing = session.scalar(
            select(CaseLink.case_id)
            .where(CaseLink.company_id == company_id, CaseLink.message_id == msg_uuid)
            .order_by(CaseLink.created_at.desc())
            .limit(1)
        )
        if existing is not None:
            return {"case_id": str(existing)}
    ensured = on_demand.ensure_case(engine, settings, company_id, msg_uuid)
    return {"case_id": str(ensured) if ensured else None}


@router.post(
    "/{contact_id}/messages/{message_id}/reply-mail",
    response_model=SendEmailReplyResponse,
    summary="Send Email Reply into Gmail Thread (not available)",
    description="Refused: replies leave EstateOS only as approved drafts, through the sender.",
)
def send_email_reply(contact_id: str, message_id: str, payload: SendEmailReplyRequest) -> SendEmailReplyResponse:
    """Never records or reports a send that did not happen (CLAUDE.md invariant 5: only app/sender sends)."""
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=NO_DIRECT_SEND)


@router.post(
    "/{contact_id}/whatsapp/generate-drafts",
    dependencies=[Depends(draft_limit)],
    response_model=GenerateDraftsResponse,
    summary="Generate 3 AI Draft Variants for WhatsApp",
    description=(
        "Generates 3 quick chat draft replies for WhatsApp, "
        "checking existing pipeline ActionRow or invoking Proposer agent."
    ),
)
def generate_whatsapp_drafts(
    contact_id: str,
    payload: GenerateDraftsRequest,
    engine: Annotated[Engine, Depends(get_engine)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    principal: Annotated[Principal, Depends(require_session)],
) -> GenerateDraftsResponse:
    """Produces 3 chat-optimized WhatsApp replies via existing ActionRow or live Proposer agent."""
    company_id = principal.company_id
    labels = [
        "Option 1: Direct Confirmation",
        "Option 2: Clarification / Photo",
        "Option 3: Time Slot Proposal",
    ]
    latest_inbound_msg_id: UUID | None = None

    with Session(engine) as session:
        if _is_uuid(contact_id):
            person_id = UUID(contact_id)
            channels = session.scalars(
                select(ChannelIdentity.identity).where(
                    ChannelIdentity.company_id == company_id,
                    ChannelIdentity.person_id == person_id,
                    ChannelIdentity.channel == Channel.whatsapp,
                )
            ).all()
            if channels:
                msg = session.scalars(
                    select(MessageRow)
                    .where(
                        MessageRow.company_id == company_id,
                        MessageRow.channel == Channel.whatsapp,
                        MessageRow.direction == Direction.inbound,
                        MessageRow.sender_identity.in_(channels),
                        not_chat_only(),
                    )
                    .order_by(MessageRow.sent_at.desc(), MessageRow.created_at.desc())
                ).first()
                if msg:
                    latest_inbound_msg_id = msg.id

    variants: list[str] = []
    if latest_inbound_msg_id:
        variants = [] if payload.guidance else _waiting_variants(engine, company_id, latest_inbound_msg_id)
        if not variants:
            case_id = on_demand.ensure_case(engine, settings, company_id, latest_inbound_msg_id)
            if case_id is not None:
                variants = _drafted_variants(
                    engine, settings, company_id, case_id, latest_inbound_msg_id, payload.guidance
                )
    # No canned replies: a made-up promise or visit time is worse than no draft.
    shown_id = str(latest_inbound_msg_id) if variants else contact_id
    return GenerateDraftsResponse(message_id=shown_id, drafts=_items(variants, labels))


@router.post(
    "/{contact_id}/messages/{message_id}/enhance",
    dependencies=[Depends(draft_limit)],
    response_model=EnhanceContactDraftResponse,
    summary="Enhance Email Draft for Contact",
    description="Enhances an email draft with gap analysis, targeted lookups, and owner instructions.",
)
def enhance_email_draft(
    contact_id: str,
    message_id: str,
    payload: EnhanceContactDraftRequest,
    engine: Annotated[Engine, Depends(get_engine)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    principal: Annotated[Principal, Depends(require_session)],
) -> EnhanceContactDraftResponse:
    if not _is_uuid(message_id):
        raise HTTPException(status_code=400, detail="Invalid message ID")
    msg_uuid = UUID(message_id)

    case_id = on_demand.ensure_case(engine, settings, principal.company_id, msg_uuid)
    if case_id is None:
        raise HTTPException(status_code=404, detail="No active thread case found for this message")

    res = enhance.enhance_draft(
        engine,
        settings,
        principal.company_id,
        case_id,
        instruction=payload.instruction,
        current_text=payload.current_text,
        message_id=msg_uuid,
    )
    if not res.ok or not res.variants:
        return EnhanceContactDraftResponse(
            ok=False,
            enhanced_text="",
            variants=[],
            sources_used=list(res.sources_used),
            problem=res.problem or "Could not enhance email draft.",
        )
    return EnhanceContactDraftResponse(
        ok=True,
        enhanced_text=res.variants[0],
        variants=list(res.variants),
        sources_used=list(res.sources_used),
    )


@router.post(
    "/{contact_id}/whatsapp/enhance",
    dependencies=[Depends(draft_limit)],
    response_model=EnhanceContactDraftResponse,
    summary="Enhance WhatsApp Draft for Contact",
    description="Enhances a WhatsApp draft with gap analysis, targeted lookups, and owner instructions.",
)
def enhance_whatsapp_draft(
    contact_id: str,
    payload: EnhanceContactDraftRequest,
    engine: Annotated[Engine, Depends(get_engine)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    principal: Annotated[Principal, Depends(require_session)],
) -> EnhanceContactDraftResponse:
    if not _is_uuid(contact_id):
        raise HTTPException(status_code=400, detail="Invalid contact ID")
    person_id = UUID(contact_id)

    with Session(engine) as session:
        channels = session.scalars(
            select(ChannelIdentity.identity).where(
                ChannelIdentity.company_id == principal.company_id,
                ChannelIdentity.person_id == person_id,
                ChannelIdentity.channel == Channel.whatsapp,
            )
        ).all()
        if not channels:
            raise HTTPException(status_code=404, detail="No WhatsApp identity found for contact")

        msg = session.scalars(
            select(MessageRow)
            .where(
                MessageRow.company_id == principal.company_id,
                MessageRow.channel == Channel.whatsapp,
                MessageRow.direction == Direction.inbound,
                MessageRow.sender_identity.in_(channels),
                not_chat_only(),
            )
            .order_by(MessageRow.sent_at.desc(), MessageRow.created_at.desc())
        ).first()
        if msg is None:
            raise HTTPException(status_code=404, detail="No WhatsApp messages on record for contact")

        target_msg_id = msg.id

    case_id = on_demand.ensure_case(engine, settings, principal.company_id, target_msg_id)
    if case_id is None:
        raise HTTPException(status_code=404, detail="No active thread case found for WhatsApp message")

    res = enhance.enhance_draft(
        engine,
        settings,
        principal.company_id,
        case_id,
        instruction=payload.instruction,
        current_text=payload.current_text,
        message_id=target_msg_id,
    )
    if not res.ok or not res.variants:
        return EnhanceContactDraftResponse(
            ok=False,
            enhanced_text="",
            variants=[],
            sources_used=list(res.sources_used),
            problem=res.problem or "Could not enhance WhatsApp draft.",
        )
    return EnhanceContactDraftResponse(
        ok=True,
        enhanced_text=res.variants[0],
        variants=list(res.variants),
        sources_used=list(res.sources_used),
    )
