"""Drafts API routes: list EstateOS & Gmail drafts, save/edit compose drafts, discard, or send via app.sender."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Engine, and_, or_, select
from sqlalchemy.orm import Session

from app.api.deps import WorkflowClient, get_engine, get_ingest_deps, get_workflow_client
from app.api.inbox import decide as inbox_decide
from app.api.inbox.mailbox_helpers import CamelModel, as_str_list, company_gmail_addresses, make_snippet
from app.api.inbox.recipients import owner_recipients, set_recipients
from app.api.v1 import enqueue
from app.api.v1.access import require_section
from app.api.v1.auth import Principal, require_session
from app.api.v1.session_limits import decide_limit
from app.channels.gmail.google import GmailApiError
from app.channels.gmail.html_sanitize import sanitize_email_html
from app.channels.gmail.mime import parse_email
from app.channels.gmail.ports import GmailFolderMailbox
from app.context.persona import clean_signature
from app.contracts import ActionType, ButtonChoice, Category, Channel, Direction, Urgency
from app.contracts.message import normalise_identity
from app.core.errors import GmailNotConnectedError, UnsafeConfigurationError
from app.core.logging import get_logger
from app.db.enums import ActionStatus, ApprovalStatus
from app.db.models import ActionRow, Approval, Case, CaseLink, ChannelIdentity, Company, MessageRow
from app.ingestion.process import IngestDeps
from app.pipeline import case_repo, dashboard_decisions

router = APIRouter()
log = get_logger(__name__)

DraftSource = Literal["estateos", "gmail"]
DraftSourceFilter = Literal["all", "estateos", "gmail"]


class DraftItem(CamelModel):
    id: str
    source: DraftSource
    kind: Literal["reply", "compose", "gmail"]
    action_id: str | None = None
    approval_id: str | None = None
    case_id: str | None = None
    gmail_draft_id: str | None = None
    thread_ref: str | None = None
    mailbox: str | None = None
    to: list[str] = Field(default_factory=list)
    cc: list[str] = Field(default_factory=list)
    bcc: list[str] = Field(default_factory=list)
    subject: str = ""
    snippet: str = ""
    body: str = ""
    body_html: str | None = None
    variants: list[str] = Field(default_factory=list)
    editable: bool = True
    sendable: bool = True
    updated_at: str


class DraftCounts(BaseModel):
    all: int
    estateos: int
    gmail: int


class DraftListResponse(CamelModel):
    items: list[DraftItem]
    total: int
    counts: DraftCounts
    has_more: bool
    gmail_connected: bool = True


class SaveDraftRequest(BaseModel):
    to: str = Field(min_length=1, max_length=320)
    cc: list[str] = Field(default_factory=list, max_length=20)
    bcc: list[str] = Field(default_factory=list, max_length=20)
    subject: str = Field(default="", max_length=300)
    body: str = Field(min_length=1, max_length=20000)


class UpdateDraftRequest(BaseModel):
    to: str | None = Field(default=None, max_length=320)
    cc: list[str] | None = Field(default=None, max_length=20)
    bcc: list[str] | None = Field(default=None, max_length=20)
    subject: str | None = Field(default=None, max_length=300)
    signature: str | None = Field(default=None, max_length=1200)
    body: str | None = Field(default=None, max_length=20000)


class SendDraftRequest(BaseModel):
    choice: str = Field(default="d1")
    body: str | None = Field(default=None, max_length=20000)
    to: str | None = Field(default=None, max_length=320)
    cc: list[str] | None = Field(default=None, max_length=20)
    bcc: list[str] | None = Field(default=None, max_length=20)
    subject: str | None = Field(default=None, max_length=300)
    signature: str | None = Field(default=None, max_length=1200)


def _valid_email(raw: str) -> str:
    try:
        norm = normalise_identity(raw.strip())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid email address: {raw[:80]}") from exc
    if "@" not in norm:
        raise HTTPException(status_code=422, detail=f"Invalid email address: {raw[:80]}")
    return norm


def _clean_subject(raw: str) -> str:
    return "".join(ch for ch in raw if ord(ch) >= 32).strip()[:300]


def _matches_draft_query(item: DraftItem, query: str) -> bool:
    needle = query.lower()
    haystack = " ".join([item.subject, *item.to, *item.cc, item.body, item.mailbox or ""]).lower()
    return needle in haystack


def _load_case_context(
    session: Session, company_id: UUID, case_ids: list[UUID]
) -> tuple[dict[UUID, MessageRow], dict[UUID, str]]:
    """For reply drafts without explicit owner_to, resolve the thread's inbound email + subject."""
    if not case_ids:
        return {}, {}
    msg_rows = session.execute(
        select(CaseLink.case_id, MessageRow)
        .join(MessageRow, MessageRow.id == CaseLink.message_id)
        .where(
            CaseLink.company_id == company_id,
            CaseLink.case_id.in_(case_ids),
            MessageRow.company_id == company_id,
            MessageRow.channel == Channel.gmail,
            MessageRow.direction == Direction.inbound,
        )
        .order_by(MessageRow.sent_at.desc())
    ).all()
    latest_by_case: dict[UUID, MessageRow] = {}
    for cid, msg in msg_rows:
        if cid not in latest_by_case:
            latest_by_case[cid] = msg

    case_people = session.execute(
        select(Case.id, ChannelIdentity.identity)
        .join(
            ChannelIdentity,
            and_(
                ChannelIdentity.person_id == Case.primary_person_id,
                ChannelIdentity.company_id == company_id,
                ChannelIdentity.channel == Channel.gmail,
                ChannelIdentity.valid_to.is_(None),
            ),
        )
        .where(Case.company_id == company_id, Case.id.in_(case_ids))
    ).all()
    email_by_case = dict(case_people)
    return latest_by_case, email_by_case


def _estateos_draft_items(session: Session, company_id: UUID) -> list[DraftItem]:
    rows = session.execute(
        select(ActionRow, Approval)
        .outerjoin(
            Approval,
            and_(
                Approval.company_id == company_id,
                Approval.action_id == ActionRow.id,
                Approval.draft_version == ActionRow.draft_version,
                Approval.status == ApprovalStatus.pending,
            ),
        )
        .where(
            ActionRow.company_id == company_id,
            ActionRow.type == ActionType.reply_draft,
            ActionRow.payload["channel"].astext == Channel.gmail.value,
            or_(
                and_(ActionRow.status == ActionStatus.pending_approval, Approval.id.is_not(None)),
                and_(
                    ActionRow.status == ActionStatus.proposed,
                    ActionRow.payload["manual_draft"].astext == "true",
                ),
            ),
        )
        .order_by(ActionRow.created_at.desc())
    ).all()

    case_ids = list({action.case_id for action, _ in rows})
    latest_by_case, email_by_case = _load_case_context(session, company_id, case_ids)

    items: list[DraftItem] = []
    for action, approval in rows:
        payload = action.payload if isinstance(action.payload, dict) else {}
        variants = [str(v) for v in (payload.get("body_variants") or []) if isinstance(v, str)]
        body = variants[0] if variants else ""
        case_msg = latest_by_case.get(action.case_id)
        to_addr = (
            payload.get("owner_to")
            or payload.get("compose_to")
            or payload.get("suggested_to")
            or (case_msg.sender_identity if case_msg else None)
            or email_by_case.get(action.case_id)
        )
        to_list = [str(to_addr)] if to_addr else []
        cc_list = as_str_list(payload.get("cc") or payload.get("suggested_cc"))
        bcc_list = as_str_list(payload.get("bcc") or payload.get("suggested_bcc"))

        raw_sub = str(payload.get("subject") or "").strip()
        if not raw_sub and case_msg is not None and isinstance(case_msg.meta, dict):
            msg_sub = str(case_msg.meta.get("subject") or "").strip()
            if msg_sub:
                raw_sub = msg_sub if msg_sub.lower().startswith("re:") else f"Re: {msg_sub}"

        is_compose = bool(payload.get("compose"))
        stamp = str(payload.get("updated_at") or "").strip() or action.created_at.isoformat()
        items.append(
            DraftItem(
                id=str(action.id),
                source="estateos",
                kind="compose" if is_compose else "reply",
                action_id=str(action.id),
                approval_id=str(approval.id) if approval is not None else None,
                case_id=str(action.case_id),
                thread_ref=case_msg.thread_ref if case_msg is not None else None,
                to=to_list,
                cc=cc_list,
                bcc=bcc_list,
                subject=raw_sub or "(No subject)",
                snippet=make_snippet(body),
                body=body,
                variants=variants,
                editable=True,
                sendable=True,
                updated_at=stamp,
            )
        )
    return items


def _gmail_draft_items(deps: IngestDeps, addresses: list[str]) -> tuple[list[DraftItem], bool]:
    if not addresses:
        return [], False
    items: list[DraftItem] = []
    any_connected = False
    for addr in addresses:
        try:
            mailbox = deps.gmail_mailbox(addr)
            if not isinstance(mailbox, GmailFolderMailbox):
                continue
            any_connected = True
            page = mailbox.list_drafts(max_results=50)
        except (GmailNotConnectedError, UnsafeConfigurationError):
            continue
        except GmailApiError as exc:
            log.warning("drafts.gmail_list_failed", mailbox=addr, error=str(exc))
            any_connected = True
            continue

        for entry in page.drafts:
            parsed = parse_email(entry.message.raw)
            body_html = (
                sanitize_email_html(parsed.html) if isinstance(parsed.html, str) and parsed.html.strip() else None
            )
            body_text = parsed.text or ""
            items.append(
                DraftItem(
                    id=f"gmail:{addr}:{entry.id}",
                    source="gmail",
                    kind="gmail",
                    gmail_draft_id=entry.id,
                    thread_ref=entry.message.thread_id,
                    mailbox=addr,
                    to=list(parsed.to),
                    cc=list(parsed.cc),
                    subject=parsed.subject or "(No subject)",
                    snippet=make_snippet(body_text),
                    body=body_text,
                    body_html=body_html,
                    variants=[body_text] if body_text else [],
                    editable=False,
                    sendable=False,
                    updated_at=entry.message.internal_date.isoformat(),
                )
            )
    return items, any_connected


def _parse_action_uuid(draft_id: str) -> UUID:
    try:
        return UUID(draft_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Draft not found") from None


@router.get(
    "/drafts",
    response_model=DraftListResponse,
    summary="List EstateOS and Gmail Drafts",
    dependencies=[Depends(require_section("inbox"))],
)
def list_drafts(
    engine: Annotated[Engine, Depends(get_engine)],
    deps: Annotated[IngestDeps, Depends(get_ingest_deps)],
    principal: Annotated[Principal, Depends(require_session)],
    source: Annotated[DraftSourceFilter, Query()] = "all",
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DraftListResponse:
    query_text = q.strip() if q and q.strip() else None
    with Session(engine) as session:
        estateos_items = _estateos_draft_items(session, principal.company_id)
        addresses = company_gmail_addresses(session, principal.company_id)

    gmail_items, gmail_connected = _gmail_draft_items(deps, addresses) if addresses else ([], False)
    combined = [*estateos_items, *gmail_items]
    combined.sort(key=lambda item: item.updated_at, reverse=True)

    if query_text:
        combined = [item for item in combined if _matches_draft_query(item, query_text)]

    estateos_count = sum(1 for item in combined if item.source == "estateos")
    gmail_count = len(combined) - estateos_count
    counts = DraftCounts(all=len(combined), estateos=estateos_count, gmail=gmail_count)

    filtered = combined if source == "all" else [item for item in combined if item.source == source]
    page = filtered[offset : offset + limit]
    return DraftListResponse(
        items=page,
        total=len(filtered),
        counts=counts,
        has_more=offset + len(page) < len(filtered),
        gmail_connected=gmail_connected,
    )


@router.post(
    "/drafts",
    response_model=DraftItem,
    dependencies=[Depends(require_section("inbox")), Depends(decide_limit)],
    summary="Create a Compose Draft",
)
def create_compose_draft(
    req: SaveDraftRequest,
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> DraftItem:
    to_addr = _valid_email(req.to)
    cc_list = [_valid_email(addr) for addr in req.cc if addr and addr.strip()]
    bcc_list = [_valid_email(addr) for addr in req.bcc if addr and addr.strip()]
    body_text = req.body.strip()
    if not body_text:
        raise HTTPException(status_code=422, detail="Draft body cannot be blank")
    subject = _clean_subject(req.subject) or "Message from HR Real Estate"

    with Session(engine) as session, session.begin():
        person_id = session.scalar(
            select(ChannelIdentity.person_id)
            .where(
                ChannelIdentity.company_id == principal.company_id,
                ChannelIdentity.channel == Channel.gmail,
                ChannelIdentity.identity == to_addr,
                ChannelIdentity.valid_to.is_(None),
            )
            .limit(1)
        )
        case_id = case_repo.create_case(
            session, principal.company_id, person_id, Category.administration, Urgency.normal
        )
        payload: dict[str, Any] = {
            "kind": "reply_draft",
            "channel": Channel.gmail.value,
            "compose": True,
            "manual_draft": True,
            "owner_to": to_addr,
            "cc": cc_list,
            "bcc": bcc_list,
            "subject": subject,
            "body_variants": [body_text],
            "send_mode": "draft",
        }
        action = ActionRow(
            company_id=principal.company_id,
            case_id=case_id,
            type=ActionType.reply_draft,
            status=ActionStatus.proposed,
            payload=payload,
            rationale="Owner-composed email draft.",
            draft_version=1,
            prompt_version="manual/v1",
            context_ref=[],
        )
        session.add(action)
        session.flush()
        stamp = (action.created_at or datetime.now(UTC)).isoformat()
        return DraftItem(
            id=str(action.id),
            source="estateos",
            kind="compose",
            action_id=str(action.id),
            case_id=str(case_id),
            to=[to_addr],
            cc=cc_list,
            bcc=bcc_list,
            subject=subject,
            snippet=make_snippet(body_text),
            body=body_text,
            variants=[body_text],
            editable=True,
            sendable=True,
            updated_at=stamp,
        )


def _apply_draft_patch(action: ActionRow, req: UpdateDraftRequest) -> tuple[dict[str, Any], str | None]:
    payload = dict(action.payload) if isinstance(action.payload, dict) else {}
    if req.to is not None:
        if req.to.strip():
            payload["owner_to"] = _valid_email(req.to)
        else:
            payload.pop("owner_to", None)
    if req.cc is not None:
        payload["cc"] = [_valid_email(a) for a in req.cc if a and a.strip()]
    if req.bcc is not None:
        payload["bcc"] = [_valid_email(a) for a in req.bcc if a and a.strip()]
    if req.subject is not None:
        clean_sub = _clean_subject(req.subject)
        if clean_sub:
            payload["subject"] = clean_sub
    body_text: str | None = None
    if req.body is not None:
        body_text = req.body.strip()
        if not body_text:
            raise HTTPException(status_code=422, detail="Draft body cannot be blank")
    return payload, body_text


@router.patch(
    "/drafts/{draft_id}",
    response_model=DraftItem,
    dependencies=[Depends(require_section("inbox")), Depends(decide_limit)],
    summary="Update an EstateOS Draft",
)
def update_draft(
    draft_id: str,
    req: UpdateDraftRequest,
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> DraftItem:
    action_id = _parse_action_uuid(draft_id)
    now = datetime.now(UTC)

    with Session(engine) as session, session.begin():
        action = session.scalar(
            select(ActionRow).where(ActionRow.id == action_id, ActionRow.company_id == principal.company_id)
        )
        if action is None or action.type is not ActionType.reply_draft:
            raise HTTPException(status_code=404, detail="Draft not found")

        payload, body_text = _apply_draft_patch(action, req)

        if action.status is ActionStatus.proposed and payload.get("manual_draft"):
            if body_text is not None:
                payload["body_variants"] = [body_text]
            payload["updated_at"] = now.isoformat()
            action.payload = payload
        elif action.status is ActionStatus.pending_approval:
            approval = session.scalar(
                select(Approval).where(
                    Approval.company_id == principal.company_id,
                    Approval.action_id == action.id,
                    Approval.draft_version == action.draft_version,
                    Approval.status == ApprovalStatus.pending,
                )
            )
            if approval is None:
                raise HTTPException(status_code=409, detail="Draft is no longer editable")
            if body_text is not None:
                try:
                    dashboard_decisions.edit_approval(session, principal.company_id, approval.id, body_text, at=now)
                except dashboard_decisions.NotEditableError as exc:
                    raise HTTPException(status_code=409, detail="Draft is no longer editable") from exc
                payload = {**dict(action.payload), **{k: v for k, v in payload.items() if k != "body_variants"}}
            payload["updated_at"] = now.isoformat()
            action.payload = payload
        else:
            raise HTTPException(status_code=409, detail="Draft is no longer editable")

    with Session(engine) as session:
        refreshed = next(
            (item for item in _estateos_draft_items(session, principal.company_id) if item.id == draft_id),
            None,
        )
    if refreshed is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return refreshed


@router.post(
    "/drafts/{draft_id}/send",
    dependencies=[Depends(require_section("inbox")), Depends(decide_limit)],
    summary="Send an EstateOS Draft via app.sender",
)
def send_draft(
    draft_id: str,
    req: SendDraftRequest,
    engine: Annotated[Engine, Depends(get_engine)],
    client: Annotated[WorkflowClient, Depends(get_workflow_client)],
    principal: Annotated[Principal, Depends(require_session)],
) -> dict[str, Any]:
    action_id = _parse_action_uuid(draft_id)
    now = datetime.now(UTC)

    with Session(engine) as session, session.begin():
        company = session.get(Company, principal.company_id)
        if company is not None and company.paused:
            raise HTTPException(status_code=409, detail="Company communications are paused.")

        action = session.scalar(
            select(ActionRow).where(ActionRow.id == action_id, ActionRow.company_id == principal.company_id)
        )
        if action is None or action.type is not ActionType.reply_draft:
            raise HTTPException(status_code=404, detail="Draft not found")

        payload = dict(action.payload) if isinstance(action.payload, dict) else {}
        if payload.get("channel") != Channel.gmail.value:
            raise HTTPException(status_code=422, detail="Only email drafts can be sent here")

        if action.status is ActionStatus.proposed and payload.get("manual_draft"):
            if req.to is not None:
                payload["owner_to"] = _valid_email(req.to)
            if req.cc is not None:
                payload["cc"] = [_valid_email(a) for a in req.cc if a and a.strip()]
            if req.bcc is not None:
                payload["bcc"] = [_valid_email(a) for a in req.bcc if a and a.strip()]
            if req.subject is not None and _clean_subject(req.subject):
                payload["subject"] = _clean_subject(req.subject)
            if req.body is not None:
                clean_body = req.body.strip()
                if not clean_body:
                    raise HTTPException(status_code=422, detail="Draft body cannot be blank")
                payload["body_variants"] = [clean_body]

            if not payload.get("owner_to"):
                raise HTTPException(status_code=422, detail="Recipient email is required")
            variants = payload.get("body_variants") or []
            if not variants or not str(variants[0]).strip():
                raise HTTPException(status_code=422, detail="Draft body cannot be blank")

            payload["send_mode"] = "send"
            sig_clean = clean_signature(req.signature)
            if sig_clean:
                payload["signature"] = sig_clean
            action.payload = payload
            action.status = ActionStatus.approved
            approval = Approval(
                company_id=principal.company_id,
                action_id=action.id,
                draft_version=action.draft_version,
                urgency=Urgency.normal,
                status=ApprovalStatus.approved,
                choice=ButtonChoice.d1,
                decided_at=now,
            )
            session.add(approval)
            session.flush()
            approval_id_out = str(approval.id)
            version_out = action.draft_version
        else:
            target = inbox_decide.resolve(session, str(action.id), principal.company_id)
            if target.approval is None or target.action is None:
                raise HTTPException(status_code=409, detail="Draft is not awaiting approval")
            early = inbox_decide.guard(session, target, now)
            if early is not None:
                return early
            typed = owner_recipients(req.to, req.cc or [], req.bcc or [], None)
            choice = inbox_decide.CHOICES.get(req.choice, ButtonChoice.d1)
            try:
                outcome = inbox_decide.decide(session, target, choice, req.body, now)
            except dashboard_decisions.SuspiciousNeedsConfirmError:
                raise HTTPException(status_code=409, detail="confirm_suspicious_required") from None
            except dashboard_decisions.NotEditableError:
                raise HTTPException(status_code=409, detail="approval_not_editable") from None
            if typed.get("owner_to") or typed.get("cc") or typed.get("bcc"):
                set_recipients(target.action, typed)
            if req.subject and (target.action.payload or {}).get("compose"):
                clean_sub = _clean_subject(req.subject)
                if clean_sub:
                    target.action.payload = {**target.action.payload, "subject": clean_sub}
            target.action.payload = {**target.action.payload, "send_mode": "send"}
            sig_clean = clean_signature(req.signature)
            if sig_clean:
                target.action.payload = {**target.action.payload, "signature": sig_clean}
            if target.case is not None:
                inbox_decide.record_dispatch(session, target.case, target.action, now)
            if outcome.decision is None:
                raise HTTPException(status_code=409, detail="Draft could not be queued for sending")
            approval_id_out = str(target.approval.id)
            version_out = outcome.decision.draft_version

    enqueue.enqueue_execute(client, action_id, version_out, False)
    return {
        "status": "approved",
        "deliveryMode": "send",
        "approvalId": approval_id_out,
        "actionId": str(action_id),
        "draftVersion": version_out,
        "message": "Draft queued for sending.",
        "executedAt": now.isoformat(),
    }


@router.delete(
    "/drafts/{draft_id}",
    dependencies=[Depends(require_section("inbox")), Depends(decide_limit)],
    summary="Discard an EstateOS Draft",
)
def discard_draft(
    draft_id: str,
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> dict[str, Any]:
    action_id = _parse_action_uuid(draft_id)
    now = datetime.now(UTC)
    with Session(engine) as session, session.begin():
        action = session.scalar(
            select(ActionRow).where(ActionRow.id == action_id, ActionRow.company_id == principal.company_id)
        )
        if action is None or action.type is not ActionType.reply_draft:
            raise HTTPException(status_code=404, detail="Draft not found")
        payload = action.payload if isinstance(action.payload, dict) else {}
        if action.status is ActionStatus.proposed and payload.get("manual_draft"):
            action.status = ActionStatus.rejected
            action.payload = {**payload, "updated_at": now.isoformat()}
        else:
            target = inbox_decide.resolve(session, str(action.id), principal.company_id)
            if target.approval is None:
                raise HTTPException(status_code=409, detail="Draft cannot be discarded")
            if target.approval.status is ApprovalStatus.pending:
                inbox_decide.decide(session, target, ButtonChoice.rej, None, now)
    return {"ok": True, "id": draft_id}
