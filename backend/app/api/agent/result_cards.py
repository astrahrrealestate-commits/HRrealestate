"""The cards, buttons and follow-up pills of a Super Agent answer, built from what is verified: the cases the plan chose
to show (checked against those it was given), the plan's view, the columns a query returned and the cards themselves.
Nothing here reads the owner's words (spec 2026-12-03)."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.agent.cards import ActionButtonData, PreviewCardData
from app.contracts import ActionType, Intent
from app.contracts.sourced_answer import Source
from app.core.ids import case_ref as short_case_ref
from app.core.logging import get_logger
from app.db.models import ActionRow, Person, QuoteRow
from app.llm.agents.owner_qa import CaseBrief
from app.pipeline.concierge_base import StepResult
from app.pipeline.concierge_sanitize import address_for_display, redact_contact, shown_name

log = get_logger(__name__)
MAX_ROWS = 15
MAX_PILL = 60
# a pill that offers what Astra cannot do (model text, so screened like any output)
_UNSUPPORTED_PILL_RE = re.compile(
    r"\b(send\s+(?:whatsapp|gmail|email|reply\s+now|now)|"
    r"open\s+ticket\s+drawer|show\s+leak\s+photos|draft\s+plumber\s+order)\b",
    re.IGNORECASE,
)
_DRAFT_PILLS = ("Show open tickets", "What should I do first?", "Open in Inbox")
_PILLS = ("List active leases", "Show open tickets", "What should I do first?")

_VIEWS: dict[str, tuple[str, str]] = {
    "waiting": ("View Waiting Radar on Dashboard", "/"),
    "approvals": ("Review Approvals in Inbox", "/inbox?tab=needs_approval"),
    "money": ("Open in Money", "/money"),
    "financial": ("Open in Money", "/money"),
    "arrears": ("Open in Money", "/money"),
    "properties": ("Open in Properties", "/properties"),
    "units": ("Open in Properties", "/properties"),
    "tenants": ("Open in Tenants", "/tenants"),
    "contacts": ("Open in Contacts", "/contacts"),
    "calendar": ("Open Calendar", "/calendar"),
    "documents": ("Open Documents", "/documents"),
    "reports": ("Open Reports", "/reports"),
    "knowledge": ("Open Knowledge Base", "/knowledge"),
}
_MESSAGE_VIEWS = frozenset({"inbox", "messages", "message", "mail", "emails", "communication"})
_HOME_VIEWS = frozenset({"tasks", "dashboard", "home"})


def is_maintenance(brief: CaseBrief | None) -> bool:
    return brief is not None and "(maintenance)" in (brief.label or "").lower()


def view_button(view: str, case_id: str | None, brief: CaseBrief | None) -> ActionButtonData:
    """Where the plan's `view` leads; with a case, to that case."""
    name = view.lower()
    ref = short_case_ref(case_id) if case_id else ""
    if name in ("cases", "maintenance"):
        label, path = (
            (f"Open Ticket #{ref} in Maintenance", f"/maintenance?ticket={case_id}")
            if case_id
            else ("Open in Maintenance", "/maintenance")
        )
    elif name in _MESSAGE_VIEWS:
        label, path = (
            (f"Open Thread #{ref} in Messages", f"/inbox?thread=case-{case_id}")
            if case_id
            else ("Open Messages", "/inbox")
        )
    elif name in _HOME_VIEWS and case_id:
        label, path = (
            (f"Review Ticket #{ref} in Maintenance", f"/maintenance?ticket={case_id}")
            if is_maintenance(brief)
            else (f"Open Case #{ref} in Messages", f"/inbox?thread=case-{case_id}")
        )
    elif name in _HOME_VIEWS:
        label, path = "Open Today Overview", "/"
    else:
        label, path = _VIEWS.get(name, ("View on Dashboard", "/"))
    return ActionButtonData(label=label, actionType="navigate", payload=path, isPrimary=False)


def shown_cases(chosen: Sequence[UUID], briefs: Sequence[CaseBrief]) -> list[CaseBrief]:
    """The chosen cases the planner was really shown, in its order; any other id shows nothing and says nothing."""
    by_id = {b.case_id: b for b in briefs}
    return [by_id[case_id] for case_id in dict.fromkeys(chosen) if case_id in by_id]


def _contractor_on(session: Session, company_id: UUID, case_id: UUID) -> str | None:
    request = session.scalars(
        select(ActionRow)
        .where(
            ActionRow.company_id == company_id,
            ActionRow.case_id == case_id,
            ActionRow.type == ActionType.request_contractor,
        )
        .order_by(ActionRow.created_at.desc())
        .limit(1)
    ).first()
    if request is None or not isinstance(request.payload, dict):
        return None
    try:
        raw = request.payload.get("contractor_person_id")
        person = session.get(Person, UUID(str(raw))) if raw else None
        if person is not None and person.company_id != company_id:
            return None
    except (ValueError, TypeError):
        person = None
    if person is not None and person.display_name:
        return f"{person.display_name} ({person.trade.capitalize()})" if person.trade else person.display_name
    return str(request.payload["assigned_to_name"]) if request.payload.get("assigned_to_name") else None


def case_card(session: Session, company_id: UUID, brief: CaseBrief, body: str) -> PreviewCardData:
    case_id = str(brief.case_id)
    maintenance = is_maintenance(brief)
    parts = [p.strip() for p in (brief.label or "").split("·") if p.strip()]
    who = parts[0] if parts else ""
    loc = parts[1] if len(parts) > 1 else ""
    is_draft_case = who.lower().startswith("draft to ")
    if loc and not loc.lower().startswith("general"):
        unit = loc
    elif who and who != "Unknown sender":
        unit = who
    else:
        unit = "Pending draft" if is_draft_case else brief.state.replace("_", " ").capitalize()
    urgent = (brief.urgency or "").lower() in ("emergency", "high")
    clean_body = body.strip()
    if not clean_body:
        summary_text = shown_name((brief.summary or "").strip())
        clean_body = summary_text[:180] if summary_text else "Open thread to review details."
    try:
        contractor = _contractor_on(session, company_id, brief.case_id) if maintenance else None
    except Exception as exc:  # the card shows without the contractor rather than not at all
        log.warning("api.superagent.case_contractor_lookup_failed", error=type(exc).__name__)
        contractor = None
    badge = "URGENT" if urgent else ("TICKET" if maintenance else ("DRAFT" if is_draft_case else "CASE"))
    kind_title = "Ticket" if maintenance else ("Draft" if is_draft_case else "Case")
    return PreviewCardData(
        type="case_summary",
        badgeLabel=badge,
        badgeColor="rose" if urgent else "blue",
        unitLabel=unit,
        title=f"{kind_title} #{short_case_ref(case_id)} · {unit}",
        body=clean_body,
        contractor=contractor,
        status=brief.state.replace("_", " "),
        caseId=case_id,
        targetUrl=f"/maintenance?ticket={case_id}" if maintenance else f"/inbox?thread=case-{case_id}",
    )


def case_button(shown: Sequence[CaseBrief], total: int) -> ActionButtonData:
    """Under case cards: the whole list when there is more than what is shown, else the first case."""
    maintenance = all(is_maintenance(b) for b in shown)
    if total > len(shown):
        page = "Maintenance" if maintenance else "Messages"
        path = "/maintenance" if maintenance else "/inbox"
        return ActionButtonData(label=f"View all {total} cases in {page}", actionType="navigate", payload=path,
                                isPrimary=False)  # fmt: skip
    first = view_button("cases" if is_maintenance(shown[0]) else "inbox", str(shown[0].case_id), shown[0])
    return first.model_copy(update={"isPrimary": True})


@dataclass(frozen=True)
class _Table:
    columns: frozenset[str]  # any of these names the table
    badge: str
    colour: str
    title: str
    page: str
    button: str


# first match wins: the more specific columns come first
_TABLES = (
    _Table(frozenset({"Net Profit (€)", "Margin (%)"}), "PROFITABILITY", "emerald", "Property Profitability", "/money",
           "Open Money"),
    _Table(frozenset({"Invoice Number", "Overdue (€)", "Billing Month", "Collection Rate (%)"}), "RENT LEDGER",
           "amber", "Rent Ledger & Collections", "/money", "Open Money"),
    _Table(frozenset({"Amount", "Total", "Overcharge", "Maintenance Cost (€)", "Paid (€)", "Contract Rent (€)",
                      "Scheduled Rent (€)", "Collected Rent (€)"}), "FINANCE & QUOTES", "amber",
           "Financial & Rate Records", "/money", "Open Money"),
    _Table(frozenset({"Expected By", "Chase Count"}), "WAITING RADAR", "amber", "Waiting-For Items", "/waiting",
           "Open Waiting"),
    _Table(frozenset({"Doc Type", "File Name"}), "DOCUMENTS", "blue", "Documents", "/documents", "Open Documents"),
    _Table(frozenset({"Ticket", "Urgency"}), "TICKETS", "blue", "Maintenance & Support Tickets", "/maintenance",
           "Open Maintenance"),
    _Table(frozenset({"Lease Start", "Lease End", "Tenant"}), "LEASES", "emerald", "Lease & Tenant Records",
           "/tenants", "Open Tenants"),
    _Table(frozenset({"Contractor", "Trade"}), "CONTRACTORS", "amber", "Contractors", "/contacts", "Open Contacts"),
    _Table(frozenset({"Starts"}), "SCHEDULE", "emerald", "Scheduled Visits", "/calendar", "Open Calendar"),
    _Table(frozenset({"Property", "Unit", "Unit Address", "Address"}), "PROPERTIES", "blue", "Portfolio Properties",
           "/properties", "Open Properties"),
)  # fmt: skip
_OTHER = _Table(frozenset(), "PORTFOLIO DATA", "blue", "Portfolio Records", "/", "Open Dashboard")
_LEASE_FIELDS = frozenset({"Tenant", "Name", "Property", "Unit", "Lease Start", "Lease End", "Status"})


def query_card(
    display_rows: list[dict[str, Any]], columns: list[str], row_count: int
) -> tuple[PreviewCardData | None, list[ActionButtonData]]:
    """A tenant or table card from sanitised query results, labelled by its columns."""
    if not display_rows or not columns:
        return None, []
    table = next((t for t in _TABLES if t.columns & set(columns)), _OTHER)
    button = ActionButtonData(label=table.button, actionType="navigate", payload=table.page, isPrimary=True)
    if row_count == 1 and len(columns) <= 1:
        return None, [button]
    if len(display_rows) == 1 and table.badge == "LEASES":
        return _lease_card(display_rows[0]), [button]
    shown = display_rows[:MAX_ROWS]
    card = PreviewCardData(
        type="data_table",
        badgeLabel=table.badge,
        badgeColor=table.colour,
        unitLabel=f"{row_count} record{'s' if row_count != 1 else ''}",
        title=f"{table.title} ({row_count})",
        subtitle=f"Showing {len(shown)} of {row_count} matching entries" if row_count > len(shown) else None,
        columns=columns,
        rows=shown,
        totalCount=row_count,
        targetUrl=table.page,
    )
    return card, [button]


def _lease_card(row: dict[str, Any]) -> PreviewCardData:
    tenant = str(row.get("Tenant") or row.get("Name") or "Tenant")
    unit = str(row.get("Property") or row.get("Unit") or "")
    status = str(row.get("Status") or "Active")
    start, end = str(row.get("Lease Start") or ""), str(row.get("Lease End") or "")
    active = status.lower() == "active"
    return PreviewCardData(
        type="tenant_lease",
        badgeLabel="ACTIVE LEASE" if active else "LEASE",
        badgeColor="emerald" if active else "blue",
        title=tenant,
        subtitle=unit,
        unitLabel=unit,
        recipient=tenant,
        status=status,
        leaseStart=start if start and start != "—" else None,
        leaseEnd=end if end and end != "—" else None,
        body=" · ".join(f"{k}: {v}" for k, v in row.items() if v and v != "—" and k not in _LEASE_FIELDS),
        targetUrl="/tenants",
    )


def _clean_pill(raw: str) -> str:
    """Strip stray outer quote marks, whitespace, and trailing commas/semicolons emitted by LLMs."""
    pill = raw.strip().rstrip(",;").strip()
    while len(pill) >= 2 and pill[0] == pill[-1] and pill[0] in ("'", '"'):
        pill = pill[1:-1].strip().rstrip(",;").strip()
    return pill


def suggestions(raw: Sequence[str], cards: Sequence[PreviewCardData]) -> list[str]:
    """The planner's pills without unsupported or channel-mismatched ones, padded to three."""
    channels = {(c.channel or "").lower() for c in cards if c.type == "draft_message" and c.channel}
    drafted = any(c.type in ("draft_message", "notice") for c in cards)
    kept: list[str] = []
    for pill in (_clean_pill(p) for p in raw):
        low = pill.lower()
        mismatched = (channels == {"gmail"} and "whatsapp" in low) or (
            channels == {"whatsapp"} and ("gmail" in low or "email" in low)
        )
        draft_only = not drafted and low in ("make it shorter", "make reply firmer", "be firmer")
        safe = len(pill) <= MAX_PILL and redact_contact(pill) == pill  # a tap sends it as the owner's own words
        if (
            pill
            and safe
            and not mismatched
            and not draft_only
            and not _UNSUPPORTED_PILL_RE.search(low)
            and pill not in kept
        ):
            kept.append(pill)
    for pill in _DRAFT_PILLS if drafted else _PILLS:
        if pill not in kept:
            kept.append(pill)
    return kept[:3]


_BARE_PRONOUN_QUERY_RE = re.compile(
    r"^(?:reply|respond|answer|write back|chase|nudge|follow up|send|draft|mark|snooze|close)\b"
    r"(?:\s+(?:to|it|him|her|them|that|this|a|the|message|mail|email|reply|task|case))*[?.!]*$",
    re.IGNORECASE,
)
_NUMBERED_CHOICE_RE = re.compile(r"(?:^|\n)\s*(?:\d+[.)]|[-•])\s+([^\n]{3,60})")
_OR_QUESTION_RE = re.compile(
    r"(?:should i|would you like to|want me to)\s+([^?,\n]{3,42}?)\s+or\s+([^?,\n]{3,42})\?",
    re.IGNORECASE,
)


def _is_bare_vague_prompt(question: str, entities: Any) -> bool:
    """True for bare 2-4 word pronoun prompts like 'reply to him' or 'send a message' with no named entities."""
    has_entities = bool(
        getattr(entities, "people", ()) or getattr(entities, "cases", ()) or getattr(entities, "units", ())
    )
    if has_entities:
        return False
    tokens = re.findall(r"\w+", question or "")
    return len(tokens) <= 4 or bool(_BARE_PRONOUN_QUERY_RE.fullmatch((question or "").strip()))


def _safe_query_button(label: str, payload: str, *, primary: bool) -> ActionButtonData | None:
    clean_label = shown_name(" ".join(label.split()))[:48].strip()
    clean_payload = " ".join(payload.split())[:140].strip()
    if not clean_label or not clean_payload:
        return None
    if redact_contact(clean_label) != clean_label or redact_contact(clean_payload) != clean_payload:
        return None
    return ActionButtonData(label=clean_label, actionType="query", payload=clean_payload, isPrimary=primary)


def ask_option_buttons(options: Sequence[str], *, primary_first: bool = True) -> list[ActionButtonData]:
    """Clickable triage or choice buttons declared explicitly in `ConciergePlan.ask_options`."""
    buttons: list[ActionButtonData] = []
    seen: set[str] = set()
    for raw in options[:4]:
        opt = " ".join(str(raw).split()).strip()
        if not opt or opt.lower() in seen:
            continue
        seen.add(opt.lower())
        if btn := _safe_query_button(opt, opt, primary=(primary_first and not buttons)):
            buttons.append(btn)
    return buttons


def thread_link_buttons(
    cases: Sequence[CaseBrief], *, exclude_ids: frozenset[UUID] = frozenset()
) -> list[ActionButtonData]:
    """Direct clickable buttons opening each verified thread (`/inbox?thread=case-...` or `/maintenance?ticket=...`)."""
    buttons: list[ActionButtonData] = []
    seen_paths: set[str] = set()
    for brief in cases:
        if brief.case_id in exclude_ids:
            continue
        cid = str(brief.case_id)
        maintenance = is_maintenance(brief)
        path = f"/maintenance?ticket={cid}" if maintenance else f"/inbox?thread=case-{cid}"
        if path in seen_paths:
            continue
        seen_paths.add(path)
        parts = [p.strip() for p in (brief.label or "").split("·") if p.strip()]
        who = shown_name(parts[0]) if parts else ("Ticket" if maintenance else "Thread")
        if who == "Unknown sender":
            summary_hint = shown_name((brief.summary or "").split(" | ")[0].strip())
            who = summary_hint[:28].strip() if summary_hint else ("Ticket" if maintenance else "Pending draft")
        prefix = f"Ticket #{short_case_ref(cid)}" if maintenance else f"Thread #{short_case_ref(cid)}"
        label = f"{prefix}: {who}"[:46].strip()
        buttons.append(ActionButtonData(label=label, actionType="navigate", payload=path, isPrimary=False))
    return buttons


def clarification_buttons(
    question: str,
    results: Sequence[StepResult],
    entities: Any,
    answer_text: str,
    *,
    has_draft_or_data: bool = False,
) -> list[ActionButtonData]:
    """Emit clickable option buttons ONLY for complex/multi-option clarifications (never for bare vague prompts)."""
    if has_draft_or_data:
        return []

    buttons: list[ActionButtonData] = []
    # 1. Explicit clarify_options or `compose_mail` open-cases ask-backs
    for res in results:
        if isinstance(res.data, dict) and isinstance(res.data.get("clarify_options"), list):
            opts = [str(o).strip() for o in res.data["clarify_options"] if str(o).strip()]
            if opts:
                return ask_option_buttons(opts[:4], primary_first=True)
        if res.intent is Intent.compose_mail and isinstance(res.data, dict) and res.data.get("open_cases"):
            open_cases = res.data["open_cases"]
            person_name = shown_name(str(res.data.get("person_name") or ""))
            for idx, item in enumerate(open_cases[:2]):
                cid = str(item.get("case_id") or "")
                summary = shown_name(str(item.get("summary") or "open thread"))[:32]
                if cid:
                    btn = _safe_query_button(
                        f"Reply: {summary}",
                        f"Draft a reply on case #{short_case_ref(cid)}",
                        primary=(idx == 0),
                    )
                    if btn:
                        buttons.append(btn)
            new_payload = f"Start a fresh email to {person_name}" if person_name else "Start a fresh email"
            if new_btn := _safe_query_button("Start a new email", new_payload, primary=not buttons):
                buttons.append(new_btn)
            return buttons[:3]

    if _is_bare_vague_prompt(question, entities):
        return []

    # 2. Complex/specific task matching multiple candidate entities on `clarify`
    if any(r.intent is Intent.clarify for r in results):
        q_clean = " ".join((question or "").split())[:75]
        for group, is_case in (
            (getattr(entities, "cases", ()), True),
            (getattr(entities, "people", ()), False),
            (getattr(entities, "units", ()), False),
        ):
            if len(group) >= 2:
                for idx, ent in enumerate(group[:3]):
                    lbl = shown_name(str(getattr(ent, "label", "")))[:40]
                    payload = f"{q_clean} (case #{short_case_ref(str(ent.id))})" if is_case else f"{q_clean} — {lbl}"
                    if btn := _safe_query_button(lbl, payload, primary=(idx == 0)):
                        buttons.append(btn)
                return buttons

    # 3. Complex `clarify` / `research` answer presenting explicit A/B or numbered choices
    tokens = re.findall(r"\w+", question or "")
    if len(tokens) > 4 and ("?" in (answer_text or "")):
        choices_raw = [m.group(1).strip(" .,:;") for m in _NUMBERED_CHOICE_RE.finditer(answer_text or "")]
        if len(choices_raw) < 2 and (or_match := _OR_QUESTION_RE.search(answer_text or "")):
            choices_raw = [or_match.group(1).strip(" .,:;"), or_match.group(2).strip(" .,:;")]
        if 2 <= len(choices_raw) <= 3 and all(len(c.split()) <= 8 for c in choices_raw):
            for idx, opt in enumerate(choices_raw[:3]):
                if btn := _safe_query_button(opt, opt, primary=(idx == 0)):
                    buttons.append(btn)
            return buttons
    return []


def compose_sentence(card: PreviewCardData, *, nl: bool) -> str:
    """What Astra says under a brand-new mail: who it goes to and its subject. Both may come from a mail's own
    words, so they are shown as plain text."""
    to = address_for_display(card.recipient or "") or ("dit gesprek" if nl else "this thread")
    subject = shown_name(card.subject or "")
    if nl:
        about = f", onderwerp “{subject}”" if subject else ""
        review = "U kunt het bericht bekijken en hieronder op **Accept and send** klikken."
        return f"Nieuwe e-mail aan **{to}**{about}. {review}"
    about = f", subject “{subject}”" if subject else ""
    return f"New email to **{to}**{about}. You can review the message and tap **Accept and send** below."


def new_mail_only(results: Sequence[StepResult]) -> bool:
    """The turn's one draft is a new mail that the compose step really made (a compose step that only asked "who?"
    made none, and must not describe a draft of another step)."""
    drafted = [r for r in results if r.ok and (r.data or {}).get("approval_ids")]
    return len(drafted) == 1 and drafted[0].intent is Intent.compose_mail


def channel_note(asked: str | None, draft_channel: str | None, recipient: str | None) -> str:
    """A sentence before a draft that is for another channel than the one the plan says he asked for."""
    to = f" to {recipient}" if recipient else ""
    if asked == "whatsapp" and draft_channel == "gmail":
        return f"I don't have a WhatsApp number for this contact, so this draft is an email{to} instead."
    if asked == "gmail" and draft_channel == "whatsapp":
        return f"I don't have an email address for this contact, so this draft is a WhatsApp message{to} instead."
    return ""


def thread_title(question: str) -> str:
    """A conversation's title: how its first question begins."""
    words = " ".join(question.split()).strip(" ?!.,:;\"'")
    if len(words) <= 48:
        return words[:1].upper() + words[1:] or "Conversation"
    cut = words[:48].rsplit(" ", 1)[0]
    return f"{cut[:1].upper()}{cut[1:]}…"


MAX_DOCUMENTS = 3


def _document_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The rows a document step returned (found files, or the files an answer quotes), each once."""
    rows = [*(data.get("documents") or []), *(data.get("quotes") or [])]
    unique: dict[str, dict[str, Any]] = {}
    for row in rows:
        if isinstance(row, dict) and row.get("document_id"):
            unique.setdefault(str(row["document_id"]), row)
    return list(unique.values())[:MAX_DOCUMENTS]


def documents(
    results: Sequence[dict[str, Any]],
) -> tuple[list[PreviewCardData], list[ActionButtonData], list[Source]]:
    """What opens a document an answer is about: a card per file, a Drive button for the first with a Drive link, and
    a source chip each. `results`: the `data` of the document steps."""
    rows = [row for data in results for row in _document_rows(data)][:MAX_DOCUMENTS]
    cards = [
        PreviewCardData(
            type="document_item",
            badgeLabel="DOCUMENT",
            unitLabel="",
            title=str(row.get("title") or "Document"),
            body=str(row.get("snippet") or row.get("text") or ""),
            status="Flagged: check this file before you rely on it" if row.get("suspicious") else None,
            targetUrl=str(row.get("drive_url") or "/documents"),
        )
        for row in rows
    ]
    linked = next((str(r["drive_url"]) for r in rows if r.get("drive_url")), None)
    buttons = (
        [ActionButtonData(label="Open in Google Drive", actionType="external_link", payload=linked, isPrimary=True)]
        if linked
        else []
    )
    sources = [
        Source(kind="document", ref=str(r["document_id"]), label=str(r.get("title") or "Document")[:120]) for r in rows
    ]
    return cards, buttons, sources


MAX_QUOTES = 3


def quote_cards(session: Session, company_id: UUID) -> tuple[list[PreviewCardData], list[ActionButtonData]]:
    """The planner's `show_quotes` choice: the company's newest quotes as cards, with a button to Money."""
    rows = session.scalars(
        select(QuoteRow).where(QuoteRow.company_id == company_id).order_by(QuoteRow.quote_date.desc()).limit(MAX_QUOTES)
    ).all()
    cards: list[PreviewCardData] = []
    for row in rows:
        vendor = session.get(Person, row.person_id) if row.person_id else None
        name = shown_name(vendor.display_name) if vendor and vendor.display_name else "Contractor quote"
        status = row.status.value.replace("_", " ")
        cards.append(
            PreviewCardData(
                type="financial_item",
                badgeLabel="QUOTE",
                badgeColor="amber",
                unitLabel="",
                title=name,
                body=f"Status: {status}",
                amount=f"{row.currency} {row.total:,.2f}" if row.total is not None else None,
                contractor=name,
                dueDate=row.quote_date.strftime("%d %b %Y"),
                status=status,
                caseId=str(row.case_id) if row.case_id else None,
                targetUrl="/money",
            )
        )
    buttons = [ActionButtonData(label="Open in Money", actionType="navigate", payload="/money", isPrimary=True)]
    return cards, buttons if cards else []
