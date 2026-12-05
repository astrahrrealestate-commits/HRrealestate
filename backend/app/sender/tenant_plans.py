"""Send mode (spec §5): approved replies that reach the tenant. Only built when `companies.outbound_mode` is `send`.

The recipient is always `recipient.tenant_recipient`'s canonical identity, never a payload, model or raw sender
value. `assert_tenant` re-reads the mode and re-derives the recipient right before the claim; the plan is not trusted.
"""

from dataclasses import replace
from datetime import datetime
from functools import partial
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.channels.whatsapp import payloads
from app.contracts import Channel, OutboundMode
from app.db.models import ActionRow, Company, MessageRow
from app.sender.errors import SendBlockedError
from app.sender.gmail_reply import assert_addressee, attachment_ids, email_plan, thread_mailbox, thread_subject
from app.sender.gmail_target import (
    copy_list,
    final_to,
    forward_recipient,
    is_forward,
    is_new_mail,
    new_mail_contact,
)
from app.sender.plan import Plan
from app.sender.recipient import latest_inbound, tenant_recipient, whatsapp_window_open
from app.sender.signature import append_signature

WINDOW_CLOSED = "WhatsApp window closed: the tenant wrote more than 23 h ago; reply by email or wait"
UNSUPPORTED_CHANNEL = "unsupported reply channel"
EMPTY_BODY = "the approved reply is empty"
TOO_LONG = f"the approved reply is longer than WhatsApp's {payloads.TEXT_BODY_MAX} characters; shorten it or use email"


def body_refusal(body: str, channel: Channel) -> str | None:
    """The approved text is sent exactly as approved, or not at all: never trimmed."""
    if not body.strip():
        return EMPTY_BODY
    if channel is Channel.whatsapp and len(body) > payloads.TEXT_BODY_MAX:
        return TOO_LONG
    return None


def reply_channel(payload_channel: object) -> Channel:
    """Send mode answers only on the channel the proposal names: "gmail" or "whatsapp", nothing else."""
    if payload_channel == Channel.gmail.value:
        return Channel.gmail
    if payload_channel == Channel.whatsapp.value:
        return Channel.whatsapp
    raise SendBlockedError(UNSUPPORTED_CHANNEL)


def _checked_body(body: str, channel: Channel) -> str:
    reason = body_refusal(body, channel)
    if reason is not None:
        raise SendBlockedError(reason)
    return body


def tenant_gmail(session: Session, action: ActionRow, body: str, key: str) -> Plan:
    """A reply in the thread of the contact's own latest message, a standalone forward, or a brand-new mail;
    `final_to` says to whom. A typed To replaces the address only. A reply's subject comes from the stored thread,
    never from the proposal (model text Harjot did not see as the subject)."""
    force_send = (action.payload or {}).get("send_mode") == "send"
    checked_body = _checked_body(body, Channel.gmail)
    signed_body = append_signature(checked_body, (action.payload or {}).get("signature"))
    if is_forward(action):
        origin = latest_inbound(session, action.company_id, action.case_id, Channel.gmail)
        mailbox = thread_mailbox(session, origin) if origin is not None else None
        subject = str((action.payload or {}).get("subject") or "").strip() or "Fwd:"
        to = forward_recipient(action)
        plan = email_plan(session, action, None, to, subject, signed_body, key, mailbox=mailbox)
        return replace(plan, tenant_send=True, force_send=force_send, case_id=action.case_id)
    msg: MessageRow | None = None
    if is_new_mail(action):
        derive = partial(new_mail_contact, session, action)
    else:
        msg, contact = tenant_recipient(session, action.company_id, action.case_id, Channel.gmail)
        assert_addressee(session, action, msg)
        derive = partial(str, contact)
    subject = thread_subject(msg.meta.get("subject")) if msg is not None else ""
    to = final_to(action, derive)
    plan = email_plan(session, action, msg, to, subject, signed_body, key)
    return replace(plan, tenant_send=True, force_send=force_send, case_id=action.case_id)


def tenant_whatsapp(session: Session, action: ActionRow, body: str, now: datetime) -> Plan:
    """Free-form text to the contact's number, only inside the 23 h window of the contact's own last message."""
    msg, to = tenant_recipient(session, action.company_id, action.case_id, Channel.whatsapp)
    if not whatsapp_window_open(msg, now):
        raise SendBlockedError(WINDOW_CLOSED)
    payload = payloads.text(to, _checked_body(body, Channel.whatsapp))
    force_send = (action.payload or {}).get("send_mode") == "send"
    return Plan(
        Channel.whatsapp,
        to,
        whatsapp=payload,
        tenant_send=True,
        force_send=force_send,
        case_id=action.case_id,
        company_id=action.company_id,
        attachment_ids=attachment_ids(action),
    )


def tenant_plan(session: Session, action: ActionRow, body: str, key: str, now: datetime) -> Plan:
    if reply_channel(action.payload.get("channel")) is Channel.gmail:
        return tenant_gmail(session, action, body, key)
    return tenant_whatsapp(session, action, body, now)


def _shape_refusal(plan: Plan) -> str | None:
    """The address actually handed to the provider must be the planned target, and only one kind of payload."""
    if plan.channel is Channel.gmail:
        ok = plan.draft is not None and plan.mailbox is not None and plan.draft.to == plan.target
        return None if ok and plan.whatsapp is None and plan.email is None else "tenant email plan is malformed"
    if plan.channel is Channel.whatsapp:
        to = "+" + str((plan.whatsapp or {}).get("to", "")).removeprefix("+")
        ok = plan.whatsapp is not None and to == plan.target
        return None if ok and plan.draft is None and plan.email is None else "tenant WhatsApp plan is malformed"
    return f"{plan.channel.value} is not a tenant reply channel"


def tenant_refusal(plan: Plan, mode: OutboundMode | None, expected: str | None) -> str | None:
    """Pure allowlist decision for a tenant plan: the mode re-read now and the recipient re-derived now."""
    if not plan.tenant_send:
        return "not a tenant send"
    if not plan.force_send and mode is not OutboundMode.send:
        return "outbound mode is not send: tenant replies are drafts only"
    if expected is None or plan.target != expected:
        return "recipient is not the case contact"
    return _shape_refusal(plan)


def _approved_target(session: Session, company_id: UUID, case_id: UUID, plan: Plan) -> str:
    """Who the action row says this goes to, read again now. A typed To or Cc/Bcc counts only from that row."""
    action = None
    if plan.action_id is not None:
        action = session.scalar(
            select(ActionRow).where(
                ActionRow.id == plan.action_id, ActionRow.company_id == company_id, ActionRow.case_id == case_id
            )
        )
    if plan.draft is not None:
        approved = ((), ()) if action is None else (copy_list(action, "cc"), copy_list(action, "bcc"))
        if (plan.draft.cc, plan.draft.bcc) != approved:
            raise SendBlockedError("Cc/Bcc differ from what was approved")
    contact = partial(_contact_address, session, company_id, case_id, plan.channel)
    if action is None or plan.channel is not Channel.gmail:
        return contact()
    if is_forward(action):
        return forward_recipient(action)
    return final_to(action, partial(new_mail_contact, session, action) if is_new_mail(action) else contact)


def _contact_address(session: Session, company_id: UUID, case_id: UUID, channel: Channel) -> str:
    return tenant_recipient(session, company_id, case_id, channel)[1]


def assert_tenant(session: Session, company_id: UUID, plan: Plan) -> None:
    """Raise unless the company is in send mode *now* and the target is the one re-derived from the DB *now*."""
    mode = session.scalar(select(Company.outbound_mode).where(Company.id == company_id))
    expected: str | None = None
    if plan.tenant_send and (plan.force_send or mode is OutboundMode.send) and plan.case_id is not None:
        expected = _approved_target(session, company_id, plan.case_id, plan)
    reason = tenant_refusal(plan, mode, expected)
    if reason is not None:
        raise SendBlockedError(reason)
