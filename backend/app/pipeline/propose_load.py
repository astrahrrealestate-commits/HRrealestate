"""The proposer's view of one message (M13): its dossier, the role of the mail's own sender and the BRIXX fact."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.context.persona import get_persona_row
from app.context.sender_label import sender_label_for
from app.contracts import Category, Channel, Understanding
from app.contracts.categories import current_category
from app.core.email_signals import is_automated_sender, is_bounce_message, is_ooo_message
from app.core.ids import case_ref
from app.db.enums import PersonKind
from app.db.models import Case, Company, MessageRow, Person
from app.llm.agents.proposer import Contractor, Persona, ProposerContext
from app.llm.embeddings import TextEmbedder
from app.pipeline.conversation import new_part
from app.pipeline.dossier import Dossier, build_dossier
from app.pipeline.dossier_render import render_dossier
from app.pipeline.draft_language import detect_thread_reply_language
from app.pipeline.draft_research import LEGAL_DOMAINS
from app.pipeline.ticket_lookup import inspect_ticket_references


@dataclass(frozen=True)
class Loaded:
    ctx: ProposerContext
    company_id: UUID
    paused: bool
    message_ids: tuple[UUID, ...] = ()  # messages whose text is in the prompt (model_calls, erasure)
    sources: tuple[str, ...] = ()  # everything in view, labelled, for the draft's sources popover
    dossier_source: str = ""  # verified dossier text for output_guard (never guidance, draft, flagged or owner_copy)
    cited: tuple[str, ...] = ()  # documents, references and pages in view, named on the card
    ledger: str = ""  # the directory and BRIXX rent-ledger lines only: what may vouch that a payment arrived
    automated_sender: bool = False  # True for noreply/bounce/OOO senders (rules defense in depth)

    def guided(self, guidance: str | None, current: Sequence[str] = ()) -> "Loaded":
        return replace(self, ctx=replace(self.ctx, guidance=guidance, current_draft=tuple(current)))

    def retry(self, feedback: str) -> "Loaded":
        return replace(self, ctx=replace(self.ctx, quality_feedback=feedback))

    @property
    def source(self) -> str:
        """Verified text in view for the output guard: never guidance, earlier drafts, flagged or unverified text."""
        c = self.ctx
        parts = [c.subject or "", c.message_text, c.case_summary, *c.waiting]
        if self.dossier_source:
            parts.append(self.dossier_source)
        return "\n".join(parts)


def with_defaults(body: dict[str, Any]) -> dict[str, Any]:
    """Understandings stored before a field existed: no `requires_reply` (spam never needed an answer, anything else
    did) and no `sender_role` (unknown); a category written by a pre-M13 worker during a deploy."""
    out = {"sender_role": None, **body}
    if isinstance(out.get("category"), str):
        out["category"] = current_category(out["category"]).value
    if "requires_reply" not in out:
        out["requires_reply"] = out.get("category") != Category.spam.value
    return out


def _persona(session: Session, company_id: UUID) -> Persona:
    row = get_persona_row(session, company_id)
    return Persona(row.name, row.version, row.content)


def _contractors(session: Session, company_id: UUID) -> tuple[Contractor, ...]:
    rows = session.execute(
        select(Person.id, Person.display_name, Person.trade).where(
            Person.company_id == company_id, Person.kind == PersonKind.contractor, Person.valid_to.is_(None)
        )
    ).all()
    return tuple(Contractor(r[0], r[1], r[2]) for r in rows)


def _sources(d: Dossier, brixx_ref: str | None = None, case_code: str | None = None) -> tuple[str, ...]:
    out: list[str] = []
    # 1. Tenancy DB checks: ONLY if specific tenancy records were retrieved in dossier
    if d.tenancy:
        for t in d.tenancy:
            clean = t.strip()
            if clean:
                out.append(f"Database: {clean[:80]}")
    # 2. Linked case or work order: ONLY if linked to an active case/ticket
    if brixx_ref:
        out.append(f"Linked ticket: BRIXX-{brixx_ref}")
    elif case_code:
        out.append(f"Linked case: {case_code}")
    # 3. Prior email thread messages: ONLY if thread actually has prior messages
    if d.thread:
        out.append(f"Email thread: {len(d.thread)} prior message{'s' if len(d.thread) != 1 else ''}")
    elif d.sender_history:
        n_hist = len(d.sender_history)
        out.append(f"Sender history: {n_hist} earlier message{'s' if n_hist != 1 else ''}")
    # 4. Attachments read: ONLY if the message actually contained analyzed attachments
    for a in d.attachments:
        if a.filename:
            out.append(f"Attachment: {a.filename}")
    # 5. Documents & references: ONLY if documents/contracts were matched
    for p in (*d.documents, *d.references):
        if p.title:
            out.append(f"Document: {p.title}")
    # 6. Web research findings: ONLY if web research was executed
    for f in d.research:
        if f.url:
            out.append(f"Web: {f.url}")
    return tuple(dict.fromkeys(out))


def _cited(d: Dossier) -> tuple[str, ...]:
    titles = [p.title for p in (*d.documents, *d.references)]
    return tuple(dict.fromkeys([*titles, *(f.url for f in d.research)]))


def _message_ids(d: Dossier) -> tuple[UUID, ...]:
    lines = (d.current, *d.thread, *d.sender_history, *d.similar_conversations)  # every message in the prompt
    return tuple(dict.fromkeys([*(line.message_id for line in lines), *d.extra_message_ids]))


def _official(url: str) -> bool:
    """A page on the official legal sources: only those may vouch for a link, number or account in a draft."""
    host = urlsplit(url).hostname or ""
    return any(host == domain or host.endswith(f".{domain}") for domain in LEGAL_DOMAINS)


def _dossier_source(d: Dossier) -> str:
    """Verified dossier content for the output guard; flagged, owner-copy and memory text are left out."""
    thread_lines = (*d.thread, *d.sender_history, *d.older_mail)
    lines = [line.text for line in thread_lines if not line.flagged and not line.owner_copy]
    atts = [a.text for a in d.attachments if not a.flagged]
    docs = [p.text for p in (*d.documents, *d.references)]
    research = [part for f in d.research if _official(f.url) for part in (f.url, f.answer)]
    quote = [d.quote] if d.quote else []
    return "\n".join([*lines, *atts, *docs, *research, *quote, *d.tenancy, *d.owner_rules])


def load(session: Session, msg: MessageRow, case: Case, und: Understanding, embedder: TextEmbedder | None) -> Loaded:
    """The writer's role comes from the mail's own sender, not the case's main person: on a shared case a contractor's
    mail gets a contractor's reply. Without a BRIXX work order no contractor is offered (Harjot creates the ticket)."""
    company = session.get(Company, msg.company_id)
    person = session.get(Person, msg.person_id) if msg.person_id else None
    if person is not None and person.company_id != msg.company_id:
        person = None
    sender = sender_label_for(session, msg.company_id, person, role_hint=und.sender_role, contractor_hint=False)
    d = build_dossier(session, msg.company_id, msg.id, embedder)
    search_text = f"{(msg.meta or {}).get('subject') or ''}\n{new_part(msg)}"  # quoted history holds old numbers
    ticket_notes, _ = inspect_ticket_references(session, msg.company_id, search_text, own_ref=case.brixx_ref)
    zone = ZoneInfo(company.timezone if company else "Europe/Amsterdam")
    brixx_needed = case.category == Category.maintenance and not case.brixx_ref
    reply_lang = detect_thread_reply_language(
        new_part(msg),
        (msg.meta or {}).get("subject") if isinstance(msg.meta, dict) else None,
        *(line.text for line in d.thread if not line.owner_copy),
    )
    automated = msg.channel is Channel.gmail and (
        is_automated_sender(msg.sender_identity, msg.meta)
        or is_bounce_message(msg.sender_identity, meta=msg.meta)
        or is_ooo_message(meta=msg.meta)
    )
    ctx = ProposerContext(
        case_id=case.id, channel=msg.channel, subject=(msg.meta or {}).get("subject"), message_text=d.current.text,
        understanding=und, case_state=case.state.value, case_summary=case.summary, waiting=d.waiting,
        contractors=() if brixx_needed else _contractors(session, msg.company_id), mode="reply",
        persona=_persona(session, msg.company_id), sender_kind=sender.kind.value, dossier=tuple(render_dossier(d)),
        brixx_ref=case.brixx_ref, brixx_needed=brixx_needed, ticket_notes=ticket_notes,
        today=datetime.now(zone).date(), received=msg.sent_at.astimezone(zone).date(),
        reply_language=reply_lang,
    )  # fmt: skip
    case_code = f"#{case_ref(case.id)}" if case and case.id else None
    return Loaded(
        ctx,
        msg.company_id,
        bool(company and company.paused),
        _message_ids(d),
        _sources(d, brixx_ref=case.brixx_ref, case_code=case_code),
        _dossier_source(d),
        _cited(d),
        "\n".join(d.tenancy),
        automated,
    )


def with_dossier(loaded: Loaded, dossier: Dossier) -> Loaded:
    """Re-render a `Loaded` context after enriching its `Dossier` (e.g. instruction-aware enhancement)."""
    ctx = replace(loaded.ctx, dossier=tuple(render_dossier(dossier)))
    case_code = f"#{case_ref(loaded.ctx.case_id)}" if loaded.ctx.case_id else None
    return Loaded(
        ctx,
        loaded.company_id,
        loaded.paused,
        _message_ids(dossier),
        _sources(dossier, brixx_ref=loaded.ctx.brixx_ref, case_code=case_code),
        _dossier_source(dossier),
        _cited(dossier),
        "\n".join(dossier.tenancy),
        loaded.automated_sender,
    )
