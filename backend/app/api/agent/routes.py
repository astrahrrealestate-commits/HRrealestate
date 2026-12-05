"""AI Copilot / Super Agent REST API Route.

Exposes the autonomous CONCIERGE (Super Agent) and executor pipeline to the Next.js frontend Top Command Bar (⌘K).
Executes multi-step plans (case status, drafting replies, task completions/snoozing, inbox search, view navigation).
"""

import asyncio
import contextlib
import contextvars
import json
import queue
import re
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from urllib.parse import quote_plus
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from pydantic_ai.exceptions import UnexpectedModelBehavior
from sqlalchemy import Engine, func, select
from sqlalchemy import case as sql_case
from sqlalchemy.orm import Session

from app.api.agent import coverage_cache, result_cards, turn_budget, verify
from app.api.agent.calendar_step import resolve_calendar
from app.api.agent.cards import ActionButtonData, AssistantCardData, PreviewCardData, build_cards_list
from app.api.agent.cards import CardActionData as CardActionData  # re-exported: callers import the card shapes here
from app.api.agent.focus import followup_focus_lines, new_chat_fact, next_focus, switch_focus
from app.api.agent.intent_responses import (
    STAGES,
    Segment,
    calendar_segment,
    compose,
    merge,
    preview_cards,
    remember_segment,
    rest_plan,
    rest_position,
)
from app.api.agent.portfolio_facts import collect_portfolio_snapshot, render_portfolio_facts
from app.api.agent.steps import display_steps
from app.api.agent.turn_budget import TOO_SLOW, TurnBudget
from app.api.agent.turn_progress import TurnProgress
from app.api.agent.unit_label import case_unit_label
from app.api.deps import get_engine, get_settings_dep
from app.api.v1.access import require_agent
from app.api.v1.auth import Principal, require_session
from app.api.v1.session_limits import ask_limit
from app.context.compiler import SUMMARY_PREFIX, compile_concierge_context
from app.context.message_origin import company_own_addresses, reply_all_cc
from app.context.selection import rank_cases
from app.context.super_agent_prompt import build_super_agent_system_prompt
from app.contracts import ActionType, Category, Channel, ConciergePlan, Direction, Intent, PlanStep, Urgency
from app.contracts.page_context import PageContext, PageView
from app.contracts.sourced_answer import Source
from app.core.errors import AgentFailedError, BudgetExceededError, NotFoundError
from app.core.ids import case_ref as short_case_ref
from app.core.ids import new_id
from app.core.language import detect_language
from app.core.localtime import local_timeline_bounds, resolve_timezone, timeline_bucket, to_local
from app.core.logging import get_logger
from app.core.settings import Settings
from app.db.enums import MemoryStatus, PersonKind, PipelineStatus, TurnStatus
from app.db.models import (
    ActionRow,
    AgentConversation,
    AgentPageState,
    AgentTurn,
    Approval,
    Case,
    CaseLink,
    ChannelIdentity,
    Company,
    MemoryItem,
    MessageRow,
    Person,
    UnderstandingRow,
    Unit,
)
from app.llm.agents.concierge import CONCIERGE, MAX_HISTORY, NAMED_BLOCKS, concierge_prompt
from app.llm.agents.owner_qa import REFUSAL_ANSWER, CaseBrief
from app.llm.budget import CONCIERGE_PURPOSE
from app.llm.calls import CallContext, run_agent
from app.llm.embeddings import build_embedder
from app.llm.fakes_concierge import fake_concierge
from app.llm.page_blocks import PagePrompt
from app.llm.runtime import describe_model_error
from app.pipeline import case_repo, owner_commands, read_turns, understand, work_repo
from app.pipeline.batch_outcome import parse_checkpoint_reply
from app.pipeline.concierge import StepResult, run_plan
from app.pipeline.concierge_base import NEED_DETAIL, NOT_FOUND, NOT_SHOWN, Ctx, Researched, Researcher, ResearchScope
from app.pipeline.concierge_brief import summarize_if_due
from app.pipeline.concierge_bulk_drafts import resume_bulk_draft
from app.pipeline.concierge_chase import resume_bulk_chase
from app.pipeline.concierge_entities import NO_ENTITIES, Entities, resolve_entities
from app.pipeline.concierge_outcome import MAX_HISTORY_TURNS, history_lines, task_brief
from app.pipeline.concierge_proposals import FROM_CHAT_NOTE, FROM_EARLIER_NOTE, FROM_LOOKUP_NOTE
from app.pipeline.concierge_reply import prepare_plan, screen_reply
from app.pipeline.concierge_sanitize import sanitize
from app.pipeline.concierge_writes import resume_bulk_task_done
from app.pipeline.page_facts import facts_text, resolve_page_facts
from app.pipeline.page_state import CLOCK_SLACK, PAGE_TTL, page_key
from app.pipeline.turn_timings import TurnTimer
from app.superagent.chat import chat_answer
from app.superagent.research import ResearchResult, run_research
from app.superagent.source_links import with_links
from app.superagent.source_trust import with_trust
from app.superagent.turn import make_researcher
from app.tools.query_agent.agent import sanitize_rows_for_display

REPLY_ALL_HINT = "That mail had other recipients. Use Reply all on the card to add them; check each address."
router = APIRouter(prefix="/api/agent", tags=["agent"], dependencies=[Depends(require_agent)])
log = get_logger(__name__)


class AskAgentRequest(BaseModel):
    query: str = Field(description="The question or command by Harjot / owner")
    context: str | None = Field(default=None, description="Optional page context e.g. Inbox, Maintenance, Money")
    conversation_id: str | None = Field(default=None, description="Existing conversation UUID or null for new thread")
    history: list[str] | None = Field(default=None, description="Recent conversation turns for context")
    case_id: str | None = Field(default=None, description="Open case UUID on the active screen")
    thread_key: str | None = Field(default=None, description="Open thread key on the active screen")
    approval_id: str | None = Field(default=None, description="Open approval UUID on the active screen")
    task_ref: str | None = Field(default=None, description="Open task ref on the active screen")


def _parse_uuid(raw: str | None) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(raw.strip())
    except ValueError:
        return None


def _resolve_request_page(session: Session, company_id: UUID, req: AskAgentRequest) -> tuple[str, UUID | None]:
    """Resolve open-screen identifiers sent directly on the ask request (avoids pre-warm race conditions)."""
    cid = _parse_uuid(req.case_id)
    aid = _parse_uuid(req.approval_id)
    tkey = req.thread_key.strip() if req.thread_key and req.thread_key.strip() else None
    tref = req.task_ref.strip() if req.task_ref and req.task_ref.strip() else None
    if not any((cid, aid, tkey, tref)):
        return "", None
    view = PageView.thread if tkey else (PageView.case if cid else (PageView.approvals if aid else PageView.tasks))
    try:
        page_ctx = PageContext(view=view, case_id=cid, thread_key=tkey, approval_id=aid, task_ref=tref)
    except ValueError:
        return "", None
    resolved = resolve_page_facts(session, company_id, page_ctx)
    open_case_id = (resolved.case.case_id if resolved.case else None) or (
        resolved.thread_case.case_id if resolved.thread_case else None
    )
    return facts_text(resolved), open_case_id


def _context_expected_view(context: str | None) -> PageView | None:
    """Map the frontend's screen label to the PageView stored by `prewarmAgentPage`."""
    if not context or not context.strip():
        return None
    lower = context.lower()
    if "inbox" in lower:
        return PageView.inbox
    if "maintenance" in lower or "ticket" in lower:
        return PageView.case
    return PageView.other


def _fresh_matching_page_row(page_row: AgentPageState | None, req_context: str | None, now: datetime) -> bool:
    """Use `AgentPageState` fallback only within `PAGE_TTL` and when its cached view matches the screen."""
    if page_row is None or not isinstance(getattr(page_row, "resolved", None), dict):
        return False
    resolved_at = getattr(page_row, "resolved_at", None)
    if not isinstance(resolved_at, datetime):
        return False
    if resolved_at.tzinfo is None:
        resolved_at = resolved_at.replace(tzinfo=UTC)
    if not (-CLOCK_SLACK <= (now - resolved_at) <= PAGE_TTL):
        return False
    expected_view = _context_expected_view(req_context)
    stored_key = getattr(page_row, "page_key", None)
    if expected_view is not None and isinstance(stored_key, str) and stored_key:
        return stored_key == page_key(PageContext(view=expected_view))
    return True


def _conversation_history(
    session: Session,
    company_id: UUID,
    conversation_id: UUID,
    *,
    before: tuple[datetime, UUID],
    fallback: Sequence[str] | None,
) -> list[str]:
    """Load prior answered turns from Postgres (up to MAX_HISTORY_TURNS), falling back to request history."""
    exchanges = read_turns.earlier_exchanges(session, company_id, conversation_id, before, MAX_HISTORY_TURNS)
    valid = [
        item
        for item in (exchanges if isinstance(exchanges, (list, tuple)) else ())
        if isinstance(item, tuple) and len(item) == 3 and isinstance(item[0], str) and isinstance(item[2], TurnStatus)
    ]
    db_lines = history_lines(valid)
    if db_lines:
        return db_lines[-MAX_HISTORY:]
    return list((fallback or ())[-MAX_HISTORY:])


class DebugInfo(BaseModel):
    pipeline_stage: str = Field(
        default="llm_concierge",
        description="llm_concierge | calendar | regex_document | memory_rule | fake_router | domain_fallback",
    )
    fallback_reason: str | None = None


class AskAgentResponse(BaseModel):
    conversation_id: str = Field(default="", description="ID of the conversation thread in Postgres")
    conversation_title: str = Field(default="New Chat", description="Title of the thread")
    answer: str
    caseRefs: list[str] = Field(default_factory=list)
    suggestedAction: str | None = None
    actions: list[ActionButtonData] = Field(default_factory=list)
    executedAt: str
    steps: list[str] = Field(default_factory=list, description="Execution steps performed by agent")
    previewCard: PreviewCardData | None = None
    previewCards: list[PreviewCardData] = Field(default_factory=list, description="Top preview cards up to limit of 3")
    cards: list[AssistantCardData] = Field(default_factory=list, description="Polymorphic assistant cards")
    debugInfo: DebugInfo | None = None
    suggestedPrompts: list[str] = Field(default_factory=list, description="Dynamic 3 workflow suggestion pills")
    focus_state: dict[str, Any] = Field(default_factory=dict, description="Active thread focus")
    sources: list[Source] = Field(default_factory=list, description="What a researched answer rests on")


class ConversationSummaryItem(BaseModel):
    id: str
    title: str
    last_turn_at: str
    snippet: str
    pinned: bool = False
    time_bucket: str  # "Today" | "Yesterday" | "Earlier"


class ConversationListResponse(BaseModel):
    conversations: list[ConversationSummaryItem]


class TurnReplayItem(BaseModel):
    id: str
    sender: str  # "user" | "assistant"
    text: str
    timestamp: str
    steps: list[str] = Field(default_factory=list)
    previewCard: PreviewCardData | None = None
    previewCards: list[PreviewCardData] = Field(default_factory=list, description="Top preview cards up to limit of 3")
    cards: list[AssistantCardData] = Field(default_factory=list)
    actions: list[ActionButtonData] = Field(default_factory=list)
    suggestedPrompts: list[str] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)


class ConversationDetailResponse(BaseModel):
    id: str
    title: str
    pinned: bool
    last_turn_at: str
    focus_state: dict[str, Any] = Field(default_factory=dict)
    turns: list[TurnReplayItem] = Field(default_factory=list)


class UpdateConversationRequest(BaseModel):
    title: str | None = None
    pinned: bool | None = None
    hidden: bool | None = None


def _case_label(
    session: Session,
    case: Case,
    units_by_id: dict[UUID, Unit] | None = None,
    people_by_id: dict[UUID, Person] | None = None,
) -> str:
    unit = (
        (units_by_id.get(case.unit_id) if units_by_id is not None else session.get(Unit, case.unit_id))
        if case.unit_id
        else None
    )
    person = (
        (
            people_by_id.get(case.primary_person_id)
            if people_by_id is not None
            else session.get(Person, case.primary_person_id)
        )
        if case.primary_person_id
        else None
    )
    addr = (unit.address or unit.label) if unit else "General"
    name = person.display_name if person else "Unknown sender"
    cat = case.category.value if case.category else "general"
    return f"{name} · {addr} ({cat})"


def _message_coverage_fact(session: Session, company_id: UUID, now: datetime) -> str:
    """Compact per-channel message date coverage (earliest, latest, days ago, count) for <page_facts>."""
    local_now = to_local(now)
    lines = [f"Current local time: {local_now:%Y-%m-%d %H:%M} ({local_now:%A})"]
    try:
        is_chat = MessageRow.pipeline_status == PipelineStatus.skipped
        rows = coverage_cache.cached_rows(
            company_id,
            lambda: [
                tuple(r)
                for r in session.execute(
                    select(
                        MessageRow.channel,
                        is_chat,
                        func.count(MessageRow.id),
                        func.min(MessageRow.sent_at),
                        func.max(MessageRow.sent_at),
                    )
                    .where(MessageRow.company_id == company_id)
                    .group_by(MessageRow.channel, is_chat)
                    .order_by(MessageRow.channel, is_chat)
                ).all()
            ],
        )
        if not rows:
            lines.append("Message archive coverage: no messages stored yet.")
        else:
            lines.append("Message archive coverage (verified SQL):")
            for ch, chat_only, cnt, first_dt, last_dt in rows:
                ch_val = getattr(ch, "value", str(ch))
                scope = (
                    "WhatsApp (Chats)"
                    if (ch_val == "whatsapp" and chat_only)
                    else ("WhatsApp (Inbox cases)" if ch_val == "whatsapp" else "Gmail (Inbox)")
                )
                first_loc = to_local(first_dt) if first_dt else None
                last_loc = to_local(last_dt) if last_dt else None
                first_str = f"{first_loc:%Y-%m-%d %H:%M}" if first_loc else "unknown"
                if last_loc:
                    days_ago = max(0, (local_now.date() - last_loc.date()).days)
                    last_str = f"{last_loc:%Y-%m-%d %H:%M} ({days_ago} day{'s' if days_ago != 1 else ''} ago)"
                else:
                    last_str = "unknown"
                lines.append(f"- {scope}: {int(cnt or 0)} messages, from {first_str} to {last_str}")
    except Exception:
        return ""
    return "\n".join(lines)


def _system_prompt(
    query: str,
    *,
    memory_rules: Sequence[str] = (),
    page_facts: str = "",
    cases: Sequence[CaseBrief] = (),
    thread_summary: str = "",
    focus_case_id: str | None = None,
) -> str:
    return build_super_agent_system_prompt(
        cases=cases,
        query=query,
        memory_rules=memory_rules,
        page_facts=page_facts,
        thread_summary=thread_summary,
        focus_case_id=focus_case_id,
    )


def _generate_chat_answer(
    query: str,
    settings: Settings,
    engine: Engine,
    company_id: UUID,
    system_prompt: str,
    history: list[str] | None = None,
) -> str | None:
    """The direct answer on the configured model (Gemini via Pydantic AI); None means use the deterministic fallback."""
    return chat_answer(engine, settings, company_id, system_prompt, history or [], query)


def _step_sources(results: Sequence[StepResult]) -> list[Source]:
    """The sources a researched `answer` step carried (the plan's research loop, run inside run_plan)."""
    found: list[Source] = []
    for r in results:
        for raw in (r.data or {}).get("sources") or []:
            source = Source.model_validate(raw)
            if source not in found:
                found.append(source)
    return found


def _focus_case_sources(engine: Engine, company_id: UUID, case_id: str | UUID | None) -> list[Source]:
    parsed_cid = case_id if isinstance(case_id, UUID) else _parse_uuid(case_id)
    if parsed_cid is None:
        return []
    with Session(engine) as session:
        row = session.execute(
            select(MessageRow.id, MessageRow.sent_at)
            .join(CaseLink, CaseLink.message_id == MessageRow.id)
            .where(
                CaseLink.company_id == company_id,
                CaseLink.case_id == parsed_cid,
                MessageRow.company_id == company_id,
            )
            .order_by(MessageRow.sent_at.desc(), MessageRow.id.desc())
            .limit(1)
        ).first()
    if row is None:
        return []
    msg_id, sent_at = row
    label = f"Open thread ({sent_at.date().isoformat()})" if sent_at else "Open thread"
    return list(with_links(engine, company_id, [Source(kind="message", ref=str(msg_id), label=label)]))


def _entities(engine: Engine, company_id: UUID, question: str) -> Entities:
    """Who and what the question names, inside the company; a failure costs the hint, never the answer."""
    try:
        with Session(engine) as session:
            return resolve_entities(session, company_id, question)
    except Exception as exc:
        log.warning("api.superagent.entities_failed", error=type(exc).__name__)
        return NO_ENTITIES


_STEP_CALLBACK: contextvars.ContextVar[Callable[[str], None] | None] = contextvars.ContextVar(
    "agent_step_callback", default=None
)
_PROGRESS_CALLBACK: contextvars.ContextVar[TurnProgress | None] = contextvars.ContextVar(
    "agent_progress_callback", default=None
)
_ACCEPTED_CALLBACK: contextvars.ContextVar[Callable[[UUID, UUID], None] | None] = contextvars.ContextVar(
    "agent_accepted_callback", default=None
)


def _emit_step(step: str) -> None:
    cb = _STEP_CALLBACK.get()
    if cb is not None:
        with contextlib.suppress(Exception):
            cb(step)


def _research_answer(
    query: str,
    settings: Settings,
    engine: Engine,
    company_id: UUID,
    system_prompt: str,
    history: list[str] | None = None,
) -> ResearchResult | None:
    """The answer from the read-only research loop (database, messages, documents); None means use the chat answer."""
    return run_research(
        engine,
        settings,
        company_id,
        system_prompt,
        history or [],
        query,
        embedder=build_embedder(settings),
        on_step=_STEP_CALLBACK.get(),
    )


def _budgeted_researcher(engine: Engine, settings: Settings, budget: TurnBudget) -> Researcher:
    """The plan's research loop with only the time left in the turn; None (the caller answers without it) once the
    turn has researched or has no time for it."""
    on_step = _STEP_CALLBACK.get()

    def research(
        company_id: UUID, question: str, page: PagePrompt, history: Sequence[str], scope: ResearchScope
    ) -> Researched | None:
        if budget.researched:
            return None
        limited = budget.research_settings(settings)
        if limited is None:  # no time left: say so, rather than let the executor start another model call
            return Researched(TOO_SLOW)
        return make_researcher(engine, limited, on_step=on_step)(company_id, question, page, history, scope)

    return research


def _fallback_answer(
    query: str,
    settings: Settings,
    engine: Engine,
    company_id: UUID,
    system_prompt: str,
    history: list[str] | None,
    budget: TurnBudget,
) -> tuple[ResearchResult | None, str | None]:
    """(research result, answer) for a turn the plan left without one: research if the turn has not already, else the
    plain chat answer, each only inside the time left."""
    limited = budget.research_settings(settings)
    if limited is not None:
        try:
            researched = _research_answer(query, limited, engine, company_id, system_prompt, history)
        except Exception as res_err:
            log.warning("api.superagent.research_fallback_failed", error=type(res_err).__name__)
            researched = None
        if researched is not None:
            return researched, screen_reply(researched.answer)  # web pages and mail reach it: screen like a reply
    quick = budget.call_settings(settings)
    if quick is None:
        return None, TOO_SLOW
    try:
        return None, screen_reply(_generate_chat_answer(query, quick, engine, company_id, system_prompt, history))
    except Exception as chat_err:
        log.warning("api.superagent.chat_fallback_failed", error=type(chat_err).__name__)
        return None, None


def _find_case_recipient(session: Session, target_case: Case | UUID) -> tuple[str, str, str | None, str | None]:
    """WP1 Recipient resolver rules:
    - Target case can be a Case object or a case UUID.
    - If inbound message exists: use its channel, find matching identity for case.primary_person_id.
    - If no inbound message: inspect tenant identity directly on case.primary_person_id.
    - Never use an outbound message's sender as the recipient.
    - If no recipient exists, return clear reason.
    Returns: (recipient, channel, thread_ref, reason_if_missing)
    """
    try:
        case_obj = session.get(Case, target_case) if isinstance(target_case, UUID) else target_case
        if not case_obj:
            return "", "whatsapp", None, "case_not_found"

        inbound_msg = session.scalars(
            select(MessageRow)
            .join(CaseLink, CaseLink.message_id == MessageRow.id)
            .where(
                CaseLink.case_id == case_obj.id,
                MessageRow.direction == Direction.inbound,
            )
            .order_by(MessageRow.sent_at.desc(), MessageRow.id.desc())
            .limit(1)
        ).first()

        if inbound_msg:
            ch_raw = inbound_msg.channel
            chan_str = ch_raw.value if hasattr(ch_raw, "value") else str(ch_raw)
            thread_ref = inbound_msg.thread_ref

            # Primary: person channel identity matching this inbound channel
            if case_obj.primary_person_id:
                ident = session.scalars(
                    select(ChannelIdentity)
                    .where(
                        ChannelIdentity.person_id == case_obj.primary_person_id,
                        ChannelIdentity.channel == ch_raw,
                        ChannelIdentity.valid_to.is_(None),
                    )
                    .order_by(ChannelIdentity.created_at.desc())
                    .limit(1)
                ).first()
                if ident and ident.identity:
                    return str(ident.identity).strip(), chan_str, thread_ref, None

            # Secondary fallback for inbound: sender_identity on the inbound message
            if inbound_msg.sender_identity:
                sender_id = str(inbound_msg.sender_identity).strip()
                if (chan_str == "gmail" and "@" in sender_id) or (
                    chan_str == "whatsapp" and re.sub(r"[^0-9]", "", sender_id)
                ):
                    return sender_id, chan_str, thread_ref, None

            reason = f"no_{chan_str}_on_file" if case_obj.primary_person_id else "no_primary_person"
            return "", chan_str, thread_ref, reason

        # No inbound message found: inspect tenant identity directly
        if case_obj.primary_person_id:
            ident = session.scalars(
                select(ChannelIdentity)
                .where(
                    ChannelIdentity.person_id == case_obj.primary_person_id,
                    ChannelIdentity.valid_to.is_(None),
                )
                .order_by(ChannelIdentity.created_at.desc())
                .limit(1)
            ).first()
            if ident and ident.identity:
                ch_raw = ident.channel
                chan_str = ch_raw.value if hasattr(ch_raw, "value") else str(ch_raw)
                return str(ident.identity).strip(), chan_str, None, None

        return "", "whatsapp", None, "no_inbound_or_identity"
    except Exception as err:
        log.warning("api.superagent.find_case_recipient_failed", error=str(err), exc_info=True)
        return "", "whatsapp", None, "lookup_error"


def _resolve_draft_card(
    engine: Engine,
    approval_ids: list[str] | None = None,
    company_id: UUID | None = None,
    prefer_contractor: bool = False,
) -> PreviewCardData | None:
    """Consolidated helper to fetch draft message or notice preview data in a single session scope."""
    if not approval_ids:
        return None

    with Session(engine) as session:
        try:
            target_appr = None
            target_act = None

            # If prefer_contractor is requested, look for request_contractor first
            if prefer_contractor:
                for aid_str in approval_ids or []:
                    try:
                        a = session.get(Approval, UUID(aid_str))
                        if not a:
                            continue
                        act_candidate = session.get(ActionRow, a.action_id)
                        if not act_candidate or not act_candidate.payload:
                            continue
                        if act_candidate.type == ActionType.request_contractor:
                            target_appr = a
                            target_act = act_candidate
                            break
                    except Exception as skip_err:
                        log.warning("api.superagent.draft_candidate_skipped", error=type(skip_err).__name__)
                        continue

            # Prioritize reply_draft action, fallback to first valid action
            if not target_act:
                for aid_str in approval_ids or []:
                    try:
                        a = session.get(Approval, UUID(aid_str))
                        if not a:
                            continue
                        act_candidate = session.get(ActionRow, a.action_id)
                        if not act_candidate or not act_candidate.payload:
                            continue
                        if act_candidate.type == ActionType.reply_draft:
                            target_appr = a
                            target_act = act_candidate
                            break
                        elif not target_appr:
                            target_appr = a
                            target_act = act_candidate
                    except Exception as skip_err:
                        log.warning("api.superagent.draft_candidate_skipped", error=type(skip_err).__name__)
                        continue

            if not target_appr or not target_act or not target_act.payload:
                return None

            appr = target_appr
            act = target_act

            payload = act.payload
            target_case = session.get(Case, act.case_id) if act.case_id else None
            unit_label = case_unit_label(session, target_case, datetime.now(UTC).date())
            case_id_str = str(act.case_id) if act.case_id else None
            action_id_str = str(act.id)
            appr_status_str = appr.status.value if hasattr(appr.status, "value") else str(appr.status)

            # Check if this is a request_contractor action
            if act.type == ActionType.request_contractor:
                cp_raw = act.payload.get("contractor_person_id")
                contractor_p = None
                if cp_raw:
                    try:
                        contractor_p = session.get(Person, cp_raw if isinstance(cp_raw, UUID) else UUID(str(cp_raw)))
                    except (ValueError, TypeError):
                        contractor_p = None
                contractor_name = (
                    contractor_p.display_name
                    if contractor_p
                    else str(act.payload.get("assigned_to_name") or "Assigned Contractor")
                )
                contractor_email = str(act.payload.get("to") or "").strip()
                if not contractor_email and contractor_p is not None:
                    c_ident = session.scalars(
                        select(ChannelIdentity)
                        .where(
                            ChannelIdentity.company_id == act.company_id,
                            ChannelIdentity.person_id == contractor_p.id,
                            ChannelIdentity.valid_to.is_(None),
                        )
                        .order_by(ChannelIdentity.created_at.desc())
                        .limit(1)
                    ).first()
                    if c_ident and c_ident.identity:
                        contractor_email = str(c_ident.identity).strip()
                contractor_recipient = (
                    f"{contractor_name} <{contractor_email}>" if contractor_email else contractor_name
                )
                chan_str = "gmail"
                case_topic = (
                    target_case.summary.split(".")[0][:60] if target_case and target_case.summary else "Maintenance"
                )
                subj_str = str(
                    act.payload.get("subject")
                    or (f"Work Order: {case_topic} — {unit_label}" if unit_label else f"Work Order: {case_topic}")
                )
                variants = act.payload.get("body_variants") or []
                extracted_body = variants[0] if variants else (act.payload.get("text") or "")
                draft_body = extracted_body.strip()
                raw_variants = variants or [draft_body]
                card_variants = [str(v) for v in raw_variants if v]
                contractor_url = (
                    f"https://mail.google.com/mail/?view=cm&fs=1&to={quote_plus(contractor_email)}"
                    f"&su={quote_plus(subj_str)}&body={quote_plus(draft_body)}"
                    if contractor_email
                    else None
                )
                contractor_thread_url = None

                return PreviewCardData(
                    type="draft_message",
                    channel=chan_str,
                    recipient=contractor_recipient,
                    recipientsEditable=False,  # a copy-ready request to Harjot: he sends it himself
                    unitLabel=unit_label,
                    subject=subj_str,
                    body=draft_body,
                    variants=card_variants,
                    status=appr_status_str,
                    actionId=action_id_str,
                    caseId=case_id_str,
                    externalUrl=contractor_url,
                    threadSearchUrl=contractor_thread_url,
                )

            # notify_owner and other non-reply_draft types render as a notice card, never as a draft
            if act.type != ActionType.reply_draft:
                notice_text = str(
                    payload.get("text") or payload.get("summary") or "Action notice queued for owner review."
                )
                return PreviewCardData(
                    type="notice",
                    badgeLabel="NOTICE",
                    badgeColor="amber",
                    unitLabel=unit_label,
                    title="Draft Generation Notice",
                    body=notice_text,
                    actionId=action_id_str,
                    caseId=case_id_str,
                    status=appr_status_str,
                    targetUrl=f"/inbox?thread=case-{case_id_str}" if case_id_str else "/inbox",
                )

            # Strict reply_draft cards
            # A typed To or a new mail's own address wins over what the case would suggest.
            resolved_recipient = next(
                (payload[k] for k in ("owner_to", "compose_to", "suggested_to", "to", "recipient") if payload.get(k)),
                None,
            )
            channel = payload.get("channel", "whatsapp")
            resolved_thread_ref = None

            if target_case:
                recip_from_db, resolved_channel, resolved_thread_ref, _missing_reason = _find_case_recipient(
                    session, target_case
                )
                if not resolved_recipient and recip_from_db:
                    resolved_recipient = recip_from_db
                if resolved_channel and not payload.get("compose"):
                    channel = resolved_channel

            variants = payload.get("body_variants") or []
            extracted_body = (
                (variants[0] if isinstance(variants, list) and variants else "")
                or payload.get("body")
                or payload.get("text")
                or ""
            )
            draft_body = extracted_body.strip()

            clean_phone = re.sub(r"[^0-9]", "", str(resolved_recipient or ""))
            chan_str = str(channel.value if hasattr(channel, "value") else channel).lower()
            card_reply_all_cc: list[str] = []
            default_cc: list[str] = [
                str(x).strip() for x in (payload.get("cc") or payload.get("suggested_cc") or ()) if str(x).strip()
            ]
            default_bcc: list[str] = [
                str(x).strip() for x in (payload.get("bcc") or payload.get("suggested_bcc") or ()) if str(x).strip()
            ]
            if chan_str == "gmail" and target_case and not payload.get("compose"):
                latest_in = session.scalars(
                    select(MessageRow)
                    .join(CaseLink, CaseLink.message_id == MessageRow.id)
                    .where(
                        CaseLink.company_id == act.company_id,
                        CaseLink.case_id == target_case.id,
                        MessageRow.company_id == act.company_id,
                        MessageRow.direction == Direction.inbound,
                        MessageRow.channel == Channel.gmail,
                    )
                    .order_by(MessageRow.sent_at.desc(), MessageRow.id.desc())
                    .limit(1)
                ).first()
                if latest_in and isinstance(latest_in.meta, dict):
                    meta_to = latest_in.meta.get("to")
                    meta_cc = latest_in.meta.get("cc")
                    raw_to = meta_to if isinstance(meta_to, list) else []
                    raw_cc = meta_cc if isinstance(meta_cc, list) else []
                    own_addrs = company_own_addresses(session, act.company_id)
                    card_reply_all_cc = reply_all_cc(
                        [str(x) for x in raw_to],
                        [str(x) for x in raw_cc],
                        str(resolved_recipient or latest_in.sender_identity or ""),
                        own_addrs,
                    )

            is_new_compose = bool(payload.get("compose"))
            ext_url = None
            thread_url = None
            if chan_str == "whatsapp" and clean_phone:
                ext_url = (
                    f"https://wa.me/{clean_phone}?text={quote_plus(draft_body)}"
                    if draft_body
                    else f"https://wa.me/{clean_phone}"
                )
                if not is_new_compose and target_case:
                    thread_url = f"https://wa.me/{clean_phone}"
            elif chan_str == "gmail" and resolved_recipient:
                subj_str = str(payload.get("subject") or "Maintenance Update")
                ext_url = f"https://mail.google.com/mail/?view=cm&fs=1&to={quote_plus(str(resolved_recipient))}&su={quote_plus(subj_str)}&body={quote_plus(draft_body)}"
                if default_cc:
                    ext_url += f"&cc={quote_plus(','.join(default_cc))}"
                if default_bcc:
                    ext_url += f"&bcc={quote_plus(','.join(default_bcc))}"
                if resolved_thread_ref and not is_new_compose:
                    thread_url = f"https://mail.google.com/mail/u/0/#inbox/{resolved_thread_ref}"

            raw_variants = payload.get("body_variants") or []
            card_variants = [str(v) for v in raw_variants if v] if isinstance(raw_variants, list) else []
            if not card_variants and draft_body:
                card_variants = [draft_body]

            return PreviewCardData(
                type="draft_message",
                channel=chan_str,
                recipient=str(resolved_recipient or ""),
                unitLabel=unit_label,
                subject=str(payload.get("subject")) if payload.get("subject") else None,
                body=draft_body,
                variants=card_variants,
                status=appr_status_str,
                actionId=action_id_str,
                caseId=case_id_str,
                externalUrl=ext_url,
                threadSearchUrl=thread_url,
                personaName=("Harjot Singh" if act.persona_name == "Harjot (mock persona)" else act.persona_name),
                personaVersion=act.persona_version,
                defaultCc=default_cc,
                defaultBcc=default_bcc,
                replyAllCc=card_reply_all_cc,
            )
        except Exception as e:
            log.warning("api.superagent.resolve_draft_failed", error=str(e), exc_info=True)
            return None


def _clean_card_body(body: str) -> str:
    """Strip internal developer debugging, audit logs, and raw message dumps from card bodies."""
    if not body:
        return ""
    # Strip audit logs like [Action Taken: ...]
    cleaned = re.sub(r"\[Action Taken:.*?\]", "", body, flags=re.DOTALL)
    # Strip recent messages trailer like | Recent messages: ...
    if " | Recent messages:" in cleaned:
        cleaned = cleaned.split(" | Recent messages:")[0]
    # Strip any inline message logs: [dd Mmm hh:mm Inbound/Outbound...]: "..."
    cleaned = re.sub(
        r"\[\d{1,2}\s+[A-Za-z]{3}\s+\d{1,2}:\d{2}\s+(Inbound|Outbound)[^\]]*\]:?\s*(\"[^\"]*\"|'[^']*'|[^;\]]*)",
        "",
        cleaned,
    )
    # Strip leading tool chatter
    cleaned = re.sub(
        r"^(Opening (cases|inbox|maintenance|money|properties|calendar|documents|approvals)\.?\s*)+",
        "",
        cleaned.strip(),
        flags=re.IGNORECASE,
    )
    # Strip trailing quotes or separators
    cleaned = re.sub(r"(\s*\|\s*)+$", "", cleaned)
    cleaned = re.sub(r"(\s*;\s*)+$", "", cleaned)
    # Collapse extra whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


_CASE_UUID_RE = re.compile(
    r"\bcase\s+([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b",
    re.IGNORECASE,
)
_CASE_ID_LABEL_UUID_RE = re.compile(
    r"\*\*Case\s+ID:?\*\*:?\s*([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b",
    re.IGNORECASE,
)
_RAW_UUID_RE = re.compile(
    r"(?<![/?=&-])\b([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b(?![/?=&-])",
    re.IGNORECASE,
)
_ISO_DT_INLINE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::\d{2})?(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})\b")
_HIDDEN_PIPE_ID_FIELD_RE = re.compile(
    r"\*\*(?:Lease|Company|Unit|Person|Event|Action|Message)\s+id:?\*\*:?\s*#?[0-9a-f-]+\s*\|\s*",
    re.IGNORECASE,
)


def _format_iso_match(match: re.Match[str]) -> str:
    try:
        offset = "+00:00" if match.group(3) == "Z" else match.group(3)
        dt = datetime.fromisoformat(f"{match.group(1)} {match.group(2)}{offset}")
        return to_local(dt).strftime("%d %b %Y, %H:%M")
    except ValueError:
        return match.group(0)


def _clean_executive_answer(text: str) -> str:
    """Strip robotic tool-chatter prefixes, raw UUIDs/timestamps, and pipe dumps while leaving normal prose intact."""
    if not text:
        return ""
    cleaned = re.sub(
        r"^(Opening (cases|inbox|maintenance|money|properties|calendar|documents|approvals)\.?\s*)+",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    ).strip()
    cleaned = _CASE_ID_LABEL_UUID_RE.sub(lambda m: f"**Ticket #{short_case_ref(m.group(1))}**", cleaned)
    cleaned = _CASE_UUID_RE.sub(lambda m: f"Ticket #{short_case_ref(m.group(1))}", cleaned)
    cleaned = _RAW_UUID_RE.sub(lambda m: f"#{short_case_ref(m.group(1))}", cleaned)
    cleaned = re.sub(r"\bcase\s+([0-9a-f]{6,8})\b", r"Ticket #\1", cleaned, flags=re.IGNORECASE)
    cleaned = _ISO_DT_INLINE_RE.sub(_format_iso_match, cleaned)
    cleaned = _HIDDEN_PIPE_ID_FIELD_RE.sub("", cleaned)

    out_lines: list[str] = []
    for line in cleaned.splitlines():
        stripped_line = line.strip()
        is_md_table = stripped_line.startswith("|") and stripped_line.endswith("|")
        if not is_md_table and "|" in line:
            line = re.sub(r"\*\*Case\s+id:?\*\*:?\s*(#[0-9a-f]+)", r"**Ticket \1**", line, flags=re.IGNORECASE)
            line = re.sub(r"[\s\u00a0\u202f]*\|[\s\u00a0\u202f]*", " · ", line).strip(" ·")
        out_lines.append(line)
    cleaned = "\n".join(out_lines)
    return cleaned


def _owned_conversation(session: Session, principal: Principal, conversation_id: UUID) -> AgentConversation | None:
    """A conversation of the signed-in owner; anyone else's (another company's or another owner's) does not exist."""
    return session.scalars(
        select(AgentConversation).where(
            AgentConversation.id == conversation_id,
            AgentConversation.company_id == principal.company_id,
            AgentConversation.owner_id == principal.owner_id,
        )
    ).first()


def _failure_text(exc: Exception) -> str:
    """What the owner is told when there is no plan. Nothing is guessed from his words instead."""
    if isinstance(exc, BudgetExceededError):
        return verify.LIMIT_REACHED
    unreadable = isinstance(exc, AgentFailedError) and isinstance(exc.__cause__, UnexpectedModelBehavior)
    return verify.PLAN_UNREADABLE if unreadable else verify.MODEL_DOWN  # a refused key or spent credit is no wording


def _beside_done(results: Sequence[StepResult], chat: str | None, llm_failed: bool) -> str:
    """The fallback answer, after what other steps really did: it never claims nothing was done when something was."""
    done = [r.summary for r in results if r.ok and r.intent != Intent.answer and r.summary.strip()]
    if chat:
        return "\n".join([*done, chat])
    if done:
        return "\n".join([*done, verify.REST_UNANSWERED])
    return verify.MODEL_DOWN if llm_failed else verify.CANNOT_ANSWER


def _chosen_cases(
    engine: Engine, company_id: UUID, chosen: Sequence[UUID], briefs: list[CaseBrief], entities: Entities
) -> list[CaseBrief]:
    """The plan's cases among those it was shown: the brief's, and those matched by name (closed or lower-ranked ones
    are read here, company-scoped)."""
    named = [i for i in chosen if i in entities.case_ids and all(b.case_id != i for b in briefs)]
    extra: list[CaseBrief] = []
    if named:
        with Session(engine) as session:
            for case in session.scalars(select(Case).where(Case.company_id == company_id, Case.id.in_(named))):
                extra.append(
                    CaseBrief(case.id, _case_label(session, case), case.state.value, case.urgency.value, case.summary)
                )
    return result_cards.shown_cases(chosen, [*briefs, *extra])


def _candidates(entities: Entities, briefs: list[CaseBrief]) -> list[str]:
    return verify.candidates(entities.case_ids, briefs)


def _unmatched(engine: Engine, company_id: UUID, names: Sequence[str], dutch: bool, said: str) -> str:
    with Session(engine) as session:
        units = session.scalars(select(Unit).where(Unit.company_id == company_id, Unit.valid_to.is_(None))).all()
        people = session.scalars(select(Person).where(Person.company_id == company_id, Person.valid_to.is_(None))).all()
        addresses = [u.address or u.label for u in units if u.address or u.label]
        known = addresses + [p.display_name for p in people if p.display_name]
        classified = [p.display_name for p in people if p.display_name and p.kind != PersonKind.other]
    return verify.unmatched_note(names, known, "nl" if dutch else "en", said=said, offered=addresses + classified)


def _api_steps(
    engine: Engine, company_id: UUID, briefs: list[CaseBrief], *, owner_query: str = ""
) -> dict[Intent, Callable[[PlanStep], Segment]]:
    """The plan steps this route answers with its own cards (`intent_responses`), each in a short session of its own;
    `compose` sends every other step to `run_plan`. A `calendar` step's text is the planner's: the helper reads a time
    from it and matches it against the company's own cases and contractors; every id and invitee comes from those
    rows."""

    def remember(step: PlanStep) -> Segment:
        _emit_step("start:remember")
        try:
            with Session(engine) as session:
                return remember_segment(session, company_id, step)
        finally:
            _emit_step("done:remember")

    def calendar(step: PlanStep) -> Segment:
        _emit_step("start:calendar")
        try:
            return calendar_segment(resolve_calendar(step, engine, company_id, owner_query=owner_query))
        finally:
            _emit_step("done:calendar")

    return {Intent.remember: remember, Intent.calendar: calendar}


def _plain_reply(
    engine: Engine,
    conv_id: UUID,
    req: AskAgentRequest,
    text: str,
    stage: str,
    reason: str | None,
    now: datetime,
    *,
    user_turn_id: UUID | None = None,
    turn_id: UUID | None = None,
    started_at: datetime | None = None,
) -> AskAgentResponse:
    """A stored turn that is only a sentence: no cards or actions (the usual suggestion pills still show)."""
    return _finish_agent_response(
        engine=engine,
        conv_id=conv_id,
        req=req,
        ans_text=text,
        case_refs=[],
        suggested_action=None,
        action_buttons=[],
        step_descriptions=[],
        preview_card=None,
        cards_list=[],
        pipeline_stage=stage,
        fallback_reason=reason,
        suggestions=[],
        now=now,
        briefs=[],
        user_turn_id=user_turn_id,
        turn_id=turn_id,
        started_at=started_at,
    )


def _finish_agent_response(
    engine: Engine,
    conv_id: UUID,
    req: AskAgentRequest,
    ans_text: str,
    case_refs: list[str],
    suggested_action: str | None,
    action_buttons: list[ActionButtonData],
    step_descriptions: list[str],
    preview_card: PreviewCardData | None,
    cards_list: list[AssistantCardData],
    pipeline_stage: str,
    fallback_reason: str | None,
    suggestions: list[str],
    now: datetime,
    briefs: list[CaseBrief],
    preview_cards: list[PreviewCardData] | None = None,
    turn_id: UUID | None = None,
    sources: Sequence[Source] = (),
    open_case_id: UUID | None = None,
    user_turn_id: UUID | None = None,
    started_at: datetime | None = None,
    focus_updates: dict[str, Any] | None = None,
) -> AskAgentResponse:
    ans_text = verify.localised(_clean_executive_answer(ans_text), detect_language(req.query))
    effective_preview_cards = (
        preview_cards
        if (preview_cards is not None and len(preview_cards) > 0)
        else ([preview_card] if preview_card else [])
    )
    suggestions = result_cards.suggestions(suggestions, effective_preview_cards)
    with Session(engine) as session:
        conv = session.get(AgentConversation, conv_id)
        if not conv:  # ask_agent created or loaded it for the signed-in owner moments ago
            raise NotFoundError("conversation not found")

        if not conv.title or conv.title == "New Chat":
            conv.title = result_cards.thread_title(req.query)

        base_focus, _ = switch_focus(
            conv.focus_state or {},
            open_case_id=str(open_case_id) if open_case_id else None,
            open_thread_key=req.thread_key.strip() if req.thread_key and req.thread_key.strip() else None,
        )
        current_focus = next_focus(base_focus, preview_card.model_dump() if preview_card else None)
        if open_case_id is not None:
            current_focus["screen_case_id"] = str(open_case_id)
        else:
            current_focus.pop("screen_case_id", None)
        tkey_clean = req.thread_key.strip() if req.thread_key and req.thread_key.strip() else ""
        if tkey_clean:
            current_focus["screen_thread_key"] = tkey_clean
        else:
            current_focus.pop("screen_thread_key", None)
        if focus_updates:
            for f_key, f_val in focus_updates.items():
                if f_val is None:
                    current_focus.pop(f_key, None)
                else:
                    current_focus[f_key] = f_val

        user_at = started_at or now
        reply_at = max(datetime.now(UTC), user_at + timedelta(microseconds=1))
        conv.focus_state = current_focus
        conv.last_turn_at = reply_at

        user_turn = AgentTurn(
            id=user_turn_id or new_id(),
            company_id=conv.company_id,
            conversation_id=conv.id,
            text=req.query,
            status=TurnStatus.done,
            answer=None,
            page_context={"context": req.context},
            created_at=user_at,
        )
        session.add(user_turn)

        agent_turn = AgentTurn(
            id=turn_id or new_id(),
            company_id=conv.company_id,
            conversation_id=conv.id,
            text=req.query,
            status=TurnStatus.done,
            answer=ans_text,
            results={
                "cards": [c.model_dump() for c in cards_list],
                "previewCard": preview_card.model_dump() if preview_card else None,
                "previewCards": [c.model_dump() for c in effective_preview_cards],
                "actions": [a.model_dump() for a in action_buttons],
                "steps": step_descriptions,
                "suggestedPrompts": suggestions,
                "sources": [s.model_dump() for s in sources],
            },
            created_at=reply_at,
        )
        session.add(agent_turn)
        session.commit()
        conv_company_id = conv.company_id
        saved_turn_id = agent_turn.id
        conv_title = conv.title or "New Chat"

    summarize_if_due(engine, conv_company_id, saved_turn_id)

    return AskAgentResponse(
        conversation_id=str(conv_id),
        conversation_title=conv_title,
        answer=ans_text,
        caseRefs=case_refs,
        suggestedAction=suggested_action,
        actions=action_buttons,
        executedAt=now.isoformat(),
        steps=step_descriptions,
        previewCard=preview_card,
        previewCards=effective_preview_cards,
        cards=cards_list,
        debugInfo=DebugInfo(pipeline_stage=pipeline_stage, fallback_reason=fallback_reason),
        suggestedPrompts=suggestions,
        focus_state=current_focus,
        sources=list(sources),
    )


def _status_frames(status: "queue.SimpleQueue[dict[str, Any]]") -> Iterator[str]:
    while not status.empty():
        yield f"event: status\ndata: {json.dumps(status.get_nowait())}\n\n"


@router.post(
    "/ask/stream",
    dependencies=[Depends(ask_limit)],
    summary="Stream EstateOS Super Agent response (SSE)",
    description="Streams status heartbeats while Astra researches, followed by the final AskAgentResponse payload.",
)
async def ask_agent_stream(
    req: AskAgentRequest,
    engine: Annotated[Engine, Depends(get_engine)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    principal: Annotated[Principal, Depends(require_session)],
) -> StreamingResponse:
    async def _events() -> AsyncIterator[str]:
        status: queue.SimpleQueue[dict[str, Any]] = queue.SimpleQueue()
        progress = TurnProgress(status.put)
        token = _STEP_CALLBACK.set(progress.on_step_event)
        prog_token = _PROGRESS_CALLBACK.set(progress)
        accepted = _ACCEPTED_CALLBACK.set(
            lambda conv, turn: status.put({"stage": "accepted", "conversation_id": str(conv), "turn_id": str(turn)})
        )
        yield f"event: status\ndata: {json.dumps({'stage': 'thinking', 'label': 'Analyzing request...'})}\n\n"
        budget = TurnBudget(turn_budget.STREAM_TURN_SEC)
        task = asyncio.create_task(run_in_threadpool(_answer_turn, req, engine, settings, principal, budget))
        last_heartbeat = asyncio.get_running_loop().time()
        try:
            while not task.done():
                await asyncio.wait({task}, timeout=0.3)
                emitted = False
                for frame in _status_frames(status):
                    emitted = True
                    yield frame
                now_t = asyncio.get_running_loop().time()
                if emitted:
                    last_heartbeat = now_t
                elif not task.done() and (now_t - last_heartbeat) >= 2.0:
                    last_heartbeat = now_t
                    yield f"event: status\ndata: {json.dumps({'stage': 'heartbeat'})}\n\n"
            for frame in _status_frames(status):
                yield frame
            result = await task
            yield f"event: result\ndata: {result.model_dump_json()}\n\n"
        except HTTPException as exc:
            yield f"event: error\ndata: {json.dumps({'status': exc.status_code, 'detail': exc.detail})}\n\n"
        except Exception as exc:
            log.warning("agent.ask_stream.error", error_type=type(exc).__name__)
            yield f"event: error\ndata: {json.dumps({'status': 500, 'detail': 'Internal error'})}\n\n"
        finally:
            _STEP_CALLBACK.reset(token)
            _PROGRESS_CALLBACK.reset(prog_token)
            _ACCEPTED_CALLBACK.reset(accepted)

    return StreamingResponse(
        _events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/ask",
    dependencies=[Depends(ask_limit)],
    response_model=AskAgentResponse,
    summary="Ask EstateOS Super Agent",
    description=(
        "Natural language queries & autonomous execution across portfolio, leases, arrears, and maintenance "
        "tickets using the CONCIERGE agent."
    ),
)
def ask_agent(
    req: AskAgentRequest,
    engine: Annotated[Engine, Depends(get_engine)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
    principal: Annotated[Principal, Depends(require_session)],
) -> AskAgentResponse:
    return _answer_turn(req, engine, settings, principal, TurnBudget(turn_budget.DIRECT_TURN_SEC))


def _answer_turn(
    req: AskAgentRequest, engine: Engine, settings: Settings, principal: Principal, budget: TurnBudget
) -> AskAgentResponse:
    now = datetime.now(UTC)
    timer = TurnTimer()
    progress = _PROGRESS_CALLBACK.get()
    user_turn_id, turn_id = new_id(), new_id()  # both named up front: a dropped stream finds this answer
    pipeline_stage = "llm_concierge"
    fallback_reason = None
    with Session(engine) as session:
        company_id = principal.company_id

        # Resolve or initialize the AgentConversation thread: only one of the signed-in owner's own can be continued
        conv: AgentConversation | None = None
        if req.conversation_id:
            try:
                conv = _owned_conversation(session, principal, UUID(req.conversation_id))
            except ValueError:
                conv = None

        if not conv:
            conv = AgentConversation(
                company_id=company_id,
                owner_id=principal.owner_id,
                title="New Chat",
                focus_state={},
            )
            session.add(conv)
            session.commit()
            session.refresh(conv)

        conv_id = conv.id
        if accepted := _ACCEPTED_CALLBACK.get():  # a dropped stream can then find this turn again
            accepted(conv_id, turn_id)
        if progress is not None:
            progress.emit_stage("context", "Reading active context & history...")
        history = _conversation_history(session, company_id, conv_id, before=(now, turn_id), fallback=req.history)

        # Pull active owner memory rules (T5)
        approved_memories = list(
            session.scalars(
                select(MemoryItem.text)
                .where(MemoryItem.company_id == company_id, MemoryItem.status == MemoryStatus.active)
                .order_by(MemoryItem.created_at.desc())
                .limit(15)
            ).all()
        )

        # Resolve open-screen identifiers directly first; fall back to owner-scoped pre-warmed page facts
        req_facts_text, open_case_id = _resolve_request_page(session, company_id, req)
        page_row = session.scalars(
            select(AgentPageState)
            .where(AgentPageState.company_id == company_id, AgentPageState.owner_id == principal.owner_id)
            .order_by(AgentPageState.resolved_at.desc())
            .limit(1)
        ).first()
        page_facts_text = req_facts_text
        if not page_facts_text and page_row is not None and _fresh_matching_page_row(page_row, req.context, now):
            resolved_dict = page_row.resolved
            page_facts_text = resolved_dict.get("facts", "") or ""
            trail_line = resolved_dict.get("focus_trail", "") or ""
            if trail_line:
                page_facts_text = f"{page_facts_text}\n{trail_line}".strip() if page_facts_text else trail_line
        if not page_facts_text and req.context:
            ctx_clean = sanitize(req.context).strip()
            if ctx_clean and not ctx_clean.endswith(("The whole page", "Omnichannel Inbox (All Communications)")):
                page_facts_text = f"Active screen: {ctx_clean[:300]}"
        company_tz = resolve_timezone(session.scalar(select(Company.timezone).where(Company.id == company_id)))
        today_start, _, thirty_days_ago = local_timeline_bounds(now, company_tz)
        coverage_text = _message_coverage_fact(session, company_id, now)
        if coverage_text:
            page_facts_text = f"{page_facts_text}\n\n{coverage_text}".strip() if page_facts_text else coverage_text
        portfolio = collect_portfolio_snapshot(session, company_id, now, tz=company_tz)
        portfolio_text = render_portfolio_facts(portfolio)
        if portfolio_text:
            page_facts_text = f"{page_facts_text}\n\n{portfolio_text}".strip() if page_facts_text else portfolio_text

        urgency_order = sql_case(
            (Case.urgency == Urgency.emergency, 0),
            (Case.urgency == Urgency.high, 1),
            (Case.urgency == Urgency.normal, 2),
            else_=3,
        )
        cases = list(
            session.scalars(
                select(Case)
                .where(
                    Case.company_id == company_id,
                    Case.state.in_(case_repo.OPEN_STATES),
                    Case.category != Category.spam,
                )
                .order_by(urgency_order.asc(), Case.opened_at.desc(), Case.id.desc())
                .limit(40)
            ).all()
        )
        if open_case_id is not None and all(c.id != open_case_id for c in cases):
            open_case = session.scalar(select(Case).where(Case.company_id == company_id, Case.id == open_case_id))
            if open_case is not None:
                cases.insert(0, open_case)

        # Attach real conversation history (last 3 messages) to the top active cases
        case_ids = [c.id for c in cases[:6]]
        case_msgs_map: dict[UUID, list[str]] = {cid: [] for cid in case_ids}
        if case_ids:
            try:
                msg_rows = session.execute(
                    select(
                        CaseLink.case_id, MessageRow.direction, MessageRow.channel, MessageRow.sent_at, MessageRow.text
                    )
                    .join(MessageRow, MessageRow.id == CaseLink.message_id)
                    .where(CaseLink.company_id == company_id, CaseLink.case_id.in_(case_ids))
                    .order_by(MessageRow.sent_at.desc(), MessageRow.id.desc())
                    .limit(30)
                ).all()
                for cid, direction, channel, sent_at, text in msg_rows:
                    if len(case_msgs_map.get(cid, [])) < 3:
                        snippet = " ".join(text.split())[:180]
                        dir_val = getattr(direction, "value", str(direction))
                        dir_label = "Inbound" if dir_val == "inbound" else "Outbound"
                        date_str = to_local(sent_at).strftime("%d %b %H:%M") if sent_at else ""
                        case_msgs_map[cid].append(f'[{date_str} {dir_label} via {channel}]: "{snippet}"')
            except Exception as e:
                log.warning("api.superagent.case_msgs_enrich_failed", error=str(e))

        unit_ids = {c.unit_id for c in cases if c.unit_id is not None}
        person_ids = {c.primary_person_id for c in cases if c.primary_person_id is not None}
        units_by_id = (
            {u.id: u for u in session.scalars(select(Unit).where(Unit.company_id == company_id, Unit.id.in_(unit_ids)))}
            if unit_ids
            else {}
        )
        people_by_id = (
            {
                p.id: p
                for p in session.scalars(
                    select(Person).where(Person.company_id == company_id, Person.id.in_(person_ids))
                )
            }
            if person_ids
            else {}
        )

        action_meta_map: dict[UUID, tuple[str | None, str | None]] = {}
        missing_meta_ids = [c.id for c in cases if c.primary_person_id is None or not (c.summary or "").strip()]
        if missing_meta_ids:
            try:
                act_rows = session.scalars(
                    select(ActionRow)
                    .where(ActionRow.company_id == company_id, ActionRow.case_id.in_(missing_meta_ids))
                    .order_by(ActionRow.created_at.desc(), ActionRow.id.desc())
                ).all()
                for act in act_rows:
                    if act.case_id in action_meta_map or not isinstance(act.payload, dict):
                        continue
                    rec = (
                        act.payload.get("owner_to")
                        or act.payload.get("suggested_to")
                        or act.payload.get("compose_to")
                    )
                    subj = act.payload.get("subject")
                    rec_str = str(rec).strip() if isinstance(rec, str) and rec.strip() else None
                    subj_str = str(subj).strip() if isinstance(subj, str) and subj.strip() else None
                    if rec_str or subj_str:
                        action_meta_map[act.case_id] = (rec_str, subj_str)
            except Exception as exc:
                log.warning("api.superagent.case_action_meta_failed", error=type(exc).__name__)

        briefs = []
        compose_only_ids: set[UUID] = set()
        for c in cases:
            recent_lines = case_msgs_map.get(c.id, [])
            rec_addr, act_subj = action_meta_map.get(c.id, (None, None))
            label = _case_label(session, c, units_by_id=units_by_id, people_by_id=people_by_id)
            if c.primary_person_id is None and rec_addr:
                label = label.replace("Unknown sender", f"Draft to {rec_addr}", 1)
                compose_only_ids.add(c.id)
            summary = c.summary or ""
            if not summary.strip() and act_subj:
                subj_short = act_subj.removeprefix("HR Real Estate — ").strip()
                summary = f"Outbound draft to {rec_addr}: {subj_short}" if rec_addr else subj_short
            if getattr(c, "brixx_ref", None):
                summary = f"[Linked to BRIXX Work Order #{c.brixx_ref}] {summary}".strip()
            if recent_lines:
                summary += " | Recent messages: " + " ; ".join(reversed(recent_lines))
            briefs.append(
                CaseBrief(
                    c.id,
                    label,
                    c.state.value,
                    c.urgency.value,
                    summary,
                    awaiting_reply=(c.id in portfolio.awaiting_reply_case_ids),
                    age_bucket=timeline_bucket(c.opened_at, today_start, thirty_days_ago),
                )
            )

        # Order briefs by urgency tier first, then awaiting-our-reply, with outbound compose drafts last
        _urgency_weights = {"emergency": 0, "high": 1, "normal": 2, "low": 3}
        briefs.sort(
            key=lambda b: (
                _urgency_weights.get((b.urgency or "").lower(), 4),
                0 if b.awaiting_reply else 1,
                1 if b.case_id in compose_only_ids else 0,
            )
        )
        open_tasks = work_repo.open_tasks(session, company_id, now=now)[:20]
        tasks = [task_brief(t.id, t.title) for t in open_tasks]

    # Build prompt using context compiler with active memory rules and page facts
    entities = _entities(engine, company_id, req.query) if NAMED_BLOCKS else NO_ENTITIES
    summary_line: list[str] = []
    thread_summary = ""
    open_tkey = req.thread_key.strip() if req.thread_key and req.thread_key.strip() else None
    effective_focus, switched_context = switch_focus(
        (conv.focus_state or {}) if conv else {},
        open_case_id=str(open_case_id) if open_case_id else None,
        open_thread_key=open_tkey,
    )
    focus_cid: str | None = str(open_case_id) if open_case_id else None
    try:
        if conv:
            thread_summary = conv.summary or ""
            summary_line = [f"{SUMMARY_PREFIX}{thread_summary}"] if thread_summary.strip() else []
            if focus_cid is None:
                focus_cid = str(effective_focus.get("case_id") or "") or None
    except Exception as focus_err:  # a detached thread only costs the focus hint
        log.warning("api.superagent.focus_read_failed", error=type(focus_err).__name__)
    try:
        # Inject active thread focus if available
        focus_text = ""
        f_lines: list[str] = []
        if open_case_id is not None:
            f_lines.append(f"• Open Screen Case: #{short_case_ref(str(open_case_id))}")
        elif open_tkey:
            f_lines.append(f"• Open Screen Thread: {open_tkey}")
        if effective_focus:
            if effective_focus.get("unit_label"):
                f_lines.append(f"• Property / Unit: {effective_focus['unit_label']}")
            if effective_focus.get("recipient"):
                f_lines.append(f"• Active Contact: {effective_focus['recipient']}")
            if effective_focus.get("contractor"):
                f_lines.append(f"• Assigned Contractor: {effective_focus['contractor']}")
            if effective_focus.get("case_id") and str(effective_focus["case_id"]) != (
                str(open_case_id) if open_case_id else ""
            ):
                f_lines.append(f"• Active Ticket: #{short_case_ref(effective_focus['case_id'])}")
        if switched_context:
            f_lines.append(
                "• Context Switched: The owner just selected a DIFFERENT item on screen than earlier in this "
                "conversation. Pronouns like 'this mail', 'this email', 'it', or 'this' refer STRICTLY to the "
                "currently open item in <page_facts>, NOT earlier items in recent_messages."
            )
        saved_followup = effective_focus.get("pending_followup") if isinstance(effective_focus, dict) else None
        if switched_context:
            saved_followup = None
        if isinstance(saved_followup, dict):
            f_lines.extend(followup_focus_lines(saved_followup))
        if f_lines:
            focus_text = (
                "\n\nActive Thread Focus (Pronouns like 'he', 'him', 'this email', 'that ticket' "
                "refer to these entities):\n" + "\n".join(f_lines)
            )

        with Session(engine) as turn_session:
            prior_turns = turn_session.scalar(
                select(func.count(AgentTurn.id)).where(
                    AgentTurn.company_id == company_id, AgentTurn.conversation_id == conv_id
                )
            )
        fresh_chat_text = new_chat_fact(prior_turns or 0)
        with timer.measure("context_ms"):
            compiled = compile_concierge_context(
                question=req.query,
                recent=[*summary_line, *history],
                entities=entities.render(),
                named_blocks=NAMED_BLOCKS,
                cases=rank_cases(briefs, req.query, focus_cid),
                open_tasks=tasks,
                page_facts_text="\n\n".join(t for t in ((page_facts_text or "") + focus_text, fresh_chat_text) if t),
                owner_preferences=approved_memories,
            )
            prompt = compiled.prompt_text
        log.info(
            "api.superagent.context",
            prompt_chars=len(prompt),
            open_cases=len(briefs),
            dropped=list(compiled.dropped),
        )
    except Exception:
        prompt = concierge_prompt(req.query, history, briefs, tasks)

    plan: ConciergePlan | None = None
    results: list[StepResult] = []
    segments: list[Segment] = []  # the plan's answers in order; `results` are those of its run_plan segment
    rest_at: int | None = None  # where the run_plan segment sits among them
    case_refs: list[str] = []
    focus_updates: dict[str, Any] = {}
    ans_text: str = ""
    llm_failed = False

    saved_pending = effective_focus.get("pending_checkpoint") if isinstance(effective_focus, dict) else None
    if saved_pending is None and isinstance(effective_focus, dict):
        saved_pending = effective_focus.get("pending_bulk_draft")
    parsed_cp = parse_checkpoint_reply(req.query) if isinstance(saved_pending, dict) else None
    resumed_bulk = False
    if isinstance(saved_pending, dict):
        focus_updates["pending_checkpoint"] = None
        focus_updates["pending_bulk_draft"] = None
    if isinstance(saved_pending, dict) and parsed_cp is not None and parsed_cp.action == "cancel":
        return _finish_agent_response(
            engine=engine,
            conv_id=conv_id,
            req=req,
            ans_text="Cancelled — nothing was changed.",
            case_refs=[],
            suggested_action=None,
            action_buttons=[],
            step_descriptions=[],
            preview_card=None,
            cards_list=[],
            pipeline_stage="checkpoint_cancelled",
            fallback_reason=None,
            suggestions=[],
            now=now,
            briefs=briefs,
            turn_id=turn_id,
            open_case_id=open_case_id,
            user_turn_id=user_turn_id,
            started_at=now,
            focus_updates=focus_updates,
        )
    if isinstance(saved_pending, dict) and parsed_cp is not None:
        resumed_bulk = True
        pipeline_stage = "checkpoint_resumed"
        if progress is not None:
            progress.emit_stage("executing", "Running confirmed items...", 8)
        cp_ctx = Ctx(
            engine=engine,
            settings=settings,
            company_id=company_id,
            now=now,
            question=req.query,
            turn_id=turn_id,
        )
        cp_kind = str(saved_pending.get("kind") or "draft_reply")
        if cp_kind == "chase_now":
            cp_res = resume_bulk_chase(cp_ctx, saved_pending, parsed_cp)
        elif cp_kind == "task_done":
            cp_res = resume_bulk_task_done(cp_ctx, saved_pending, parsed_cp)
        else:
            cp_res = resume_bulk_draft(cp_ctx, saved_pending, parsed_cp)
        results = [cp_res]
        ans_text = cp_res.summary

    # 1. Try running full CONCIERGE agent via LLM (skipped when resuming a saved bulk-draft checkpoint)
    if not resumed_bulk:
        try:
            if progress is not None:
                progress.emit_stage("planning", "Analyzing intent & choosing actions...", 3)
            with timer.measure("planner_ms"):
                call_res = run_agent(engine, settings, CONCIERGE, prompt, CallContext(company_id, CONCIERGE_PURPOSE))
            plan = call_res.output
        except Exception as exc:
            llm_failed = True
            log.warning(  # a transient provider error is re-raised raw by run_agent: describe it, never log its body
                "api.superagent.llm_fallback",
                error=str(exc) if isinstance(exc, AgentFailedError) else describe_model_error(exc),
            )
            pipeline_stage = "llm_error"
            fallback_reason = f"LLM error: {type(exc).__name__}"
            # Only allow deterministic fake_concierge in offline test environments (settings.env == 'test')
            # In production/dev, reject mock plans so keyword heuristics cannot mutate live data
            if settings.env == "test":
                pipeline_stage = "fake_router"
                try:
                    fake_dict = fake_concierge(prompt)
                    plan = ConciergePlan.model_validate(fake_dict)
                except Exception as parse_err:
                    log.warning("api.superagent.fake_failed", error=str(parse_err))
                    plan = None
            else:
                return _plain_reply(
                    engine,
                    conv_id,
                    req,
                    _failure_text(exc),
                    pipeline_stage,
                    fallback_reason,
                    now,
                    user_turn_id=user_turn_id,
                    started_at=now,
                    turn_id=turn_id,
                )

    # 2. Dispatch the plan; the executor validates every step against the database
    if plan and (prepared := prepare_plan(plan)) != plan:  # as the workflow path does: a usable reply gets shown
        plan = prepared
    _draft_intents = (Intent.draft_reply, Intent.compose_mail, Intent.show_drafts)
    try:
        if plan and plan.in_scope and plan.steps:
            known_cases_list = [b.case_id for b in briefs]
            known_cases_list += [c for c in entities.case_ids if c not in known_cases_list]  # found by name
            if conv and conv.focus_state and conv.focus_state.get("case_id"):
                try:
                    f_cid = UUID(str(conv.focus_state["case_id"]))
                    if f_cid not in known_cases_list:
                        known_cases_list.append(f_cid)
                except ValueError:
                    log.warning("api.superagent.focus_case_invalid", conversation_id=str(conv.id))

            # Ensure the latest inbound message on any targeted draft/show_drafts case has an UnderstandingRow
            # so Super Agent requests never get stuck on "still being processed".
            known_set = set(known_cases_list)
            draft_case_ids: list[UUID] = []
            for st in plan.steps:
                if (
                    st.intent in _draft_intents
                    and st.case_id is not None
                    and st.case_id in known_set
                    and st.case_id not in draft_case_ids
                ):
                    draft_case_ids.append(st.case_id)
            if draft_case_ids:
                msgs_to_understand: list[UUID] = []
                with Session(engine) as und_sess:
                    for d_cid in draft_case_ids:
                        latest_msg = und_sess.scalars(
                            select(MessageRow)
                            .join(CaseLink, CaseLink.message_id == MessageRow.id)
                            .where(
                                CaseLink.company_id == company_id,
                                CaseLink.case_id == d_cid,
                                MessageRow.company_id == company_id,
                                MessageRow.direction == Direction.inbound,
                            )
                            .order_by(MessageRow.sent_at.desc(), MessageRow.id.desc())
                            .limit(1)
                        ).first()
                        if isinstance(latest_msg, MessageRow):
                            existing_und = und_sess.scalars(
                                select(UnderstandingRow)
                                .where(
                                    UnderstandingRow.company_id == company_id,
                                    UnderstandingRow.message_id == latest_msg.id,
                                )
                                .limit(1)
                            ).first()
                            if not isinstance(existing_und, UnderstandingRow):
                                msgs_to_understand.append(latest_msg.id)
                if progress is not None:
                    progress.set_plan(plan, understand_count=len(msgs_to_understand))
                for mid in msgs_to_understand:
                    try:
                        understand.understand_message(engine, settings, mid)
                        if progress is not None:
                            progress.mark_understood_one()
                    except Exception as und_err:
                        log.warning(
                            "api.superagent.inline_understand_failed",
                            message_id=str(mid),
                            error=str(und_err),
                        )
            elif progress is not None:
                progress.set_plan(plan)

            def run_rest(rest: ConciergePlan) -> list[StepResult]:
                results.extend(
                    run_plan(
                        engine,
                        settings,
                        company_id,
                        rest,
                        question=req.query,
                        now=now,
                        page=PagePrompt(facts=page_facts_text),
                        brief_cases=known_cases_list,
                        turn_id=turn_id,
                        research=_budgeted_researcher(engine, settings, budget),
                        on_step=_STEP_CALLBACK.get(),
                        history=[*summary_line, *history],
                        timer=timer,
                        pending_followup=saved_followup if isinstance(saved_followup, dict) else None,
                    )
                )
                return results

            api_steps = _api_steps(engine, company_id, briefs, owner_query=req.query)
            segments = compose(plan, api_steps, run_rest)
            rest_at = rest_position(plan, api_steps)
            if rest_at is not None:  # what follows finishes the run_plan answer: it reads the steps run_plan ran
                ans_text = segments[rest_at].text
                plan = rest_plan(plan, api_steps)
        elif not resumed_bulk:
            # out of scope is refused; a plan with nothing to do is answered below, inside what is left of the turn
            if progress is not None and plan is not None:
                progress.set_plan(plan)
            ans_text = REFUSAL_ANSWER if plan and not plan.in_scope else ""
    except Exception as exec_err:
        log.warning("api.superagent.run_plan_failed", error=str(exec_err))
        ans_text = ""

    if plan and segments and rest_at is None:  # the API layer answered every step: run_plan had nothing to do
        whole = merge(segments)
        cal_step = next((s for s in plan.steps if s.intent is Intent.calendar), None)
        api_followup: dict[str, Any] | None = None
        if cal_step is not None and whole.preview_card is None and "?" in whole.text:
            api_followup = {
                "intent": Intent.calendar.value,
                "question": whole.text[:400],
                "original_query": req.query[:400],
                "calendar_action": cal_step.calendar_action,
                "person": cal_step.person,
                "place": cal_step.place,
                "trade": cal_step.trade,
                "on": cal_step.on,
                "at": cal_step.at,
                "until": cal_step.until,
                "options": [b.label for b in whole.actions if b.actionType == "query"][:4],
            }
        api_focus_updates: dict[str, Any] = {
            **focus_updates,
            "pending_followup": api_followup,
        }
        log.info("api.superagent.timings", conversation_id=str(conv_id), turn_id=str(turn_id), **timer.final())
        return _finish_agent_response(
            engine=engine,
            conv_id=conv_id,
            req=req,
            ans_text=whole.text,
            case_refs=[],
            suggested_action=whole.actions[0].label if whole.actions else None,
            action_buttons=whole.actions,
            step_descriptions=whole.steps,
            preview_card=whole.preview_card,
            cards_list=whole.cards,
            pipeline_stage=STAGES.get(plan.steps[0].intent, pipeline_stage),
            fallback_reason=fallback_reason,
            suggestions=list(plan.suggestions),
            now=now,
            briefs=briefs,
            preview_cards=preview_cards(segments),
            turn_id=turn_id,
            open_case_id=open_case_id,
            user_turn_id=user_turn_id,
            started_at=now,
            focus_updates=api_focus_updates,
        )

    # If the response is empty or an unhandled placeholder, invoke Gemini or clean executive domain generator
    needs_fallback = not ans_text.strip() or any(
        r.intent == Intent.answer and not r.ok and r.summary != owner_commands.LIMIT_ANSWER for r in results
    )
    research_steps: tuple[str, ...] = ()
    ans_text = ans_text.replace(owner_commands.LIMIT_ANSWER, verify.LIMIT_REACHED)  # no commands run on this page
    sources = _step_sources(results)
    if not sources:
        for r in results:
            if (
                r.ok
                and not (r.data or {}).get("needs_recipient")
                and r.intent
                in (
                    Intent.draft_reply,
                    Intent.show_drafts,
                    Intent.compose_mail,
                    Intent.case_status,
                    Intent.chase_now,
                    Intent.reschedule_wait,
                    Intent.mark_received,
                )
            ):
                focus_case = (r.data or {}).get("case_id")
                for src in _focus_case_sources(engine, company_id, focus_case):
                    if src not in sources:
                        sources.append(src)
    if not sources and plan and plan.in_scope and open_case_id is not None:
        shown_ids = {*(plan.show_cases or ()), *(plan.list_cases or ())}
        if open_case_id in shown_ids:
            sources = _focus_case_sources(engine, company_id, open_case_id)
    if sources:
        sources = list(with_links(engine, company_id, sources))
    is_only_open_view = bool(results) and all(r.intent == Intent.open_view and r.ok for r in results)
    beside_api_answers = len(segments) > 1  # research prose never sits beside a rule or a visit the API layer answered
    if needs_fallback and not beside_api_answers:
        pipeline_stage = "domain_fallback"
        if progress is not None:
            progress.emit_stage(
                "executing",
                "Searching records & writing reply...",
                10 if (plan and plan.deep) else 6,
            )
        fallback_reason = fallback_reason or "Empty or placeholder response"
        system_prompt = _system_prompt(
            req.query,
            memory_rules=approved_memories,
            page_facts=page_facts_text,
            cases=briefs,
            thread_summary=thread_summary,
            focus_case_id=focus_cid,
        )
        researched, chat_resp = _fallback_answer(
            req.query, settings, engine, company_id, system_prompt, history, budget
        )
        if researched is not None:
            research_steps = researched.steps
            sources = list(researched.sources)
        ans_text = _beside_done(results, chat_resp, llm_failed)

    # 3. Build step badge labels and inspect any generated proposal cards / actions
    step_descriptions: list[str] = list(research_steps)
    dropped_warnings: list[str] = []
    draft_cards: list[PreviewCardData] = []
    seen_draft_keys: set[str] = set()
    preview_card = None
    action_buttons: list[ActionButtonData] = []

    for r in results:
        # Check if step executed successfully or was rejected/dropped
        if not r.ok:
            intent_name = r.intent.value.replace("_", " ")
            summary_low = r.summary.lower()
            if "need more detail" in summary_low:
                explanation = "Action requires a specific case or task reference."
            elif "not found" in summary_low:
                explanation = "The referenced case or task was not found."
            elif "open that case" in summary_low or "not shown" in summary_low:
                explanation = "Open that ticket first to access its details."
            else:
                explanation = r.summary
            step_descriptions.append(f"⚠️ Could not {intent_name}: {explanation}")
            dropped_warnings.append(f"• **Could not {intent_name}**: {explanation}")
        else:
            if r.intent == Intent.answer:
                if r.data and isinstance(r.data.get("steps"), list):
                    step_descriptions.extend(str(s) for s in r.data["steps"] if isinstance(s, str))
            elif r.intent == Intent.query_data:
                step_descriptions.append("Queried verified portfolio records")
                if r.data and not preview_card:
                    d_rows = r.data.get("display_rows")
                    d_cols = r.data.get("columns")
                    if not (isinstance(d_rows, list) and isinstance(d_cols, list)):
                        raw_rows = r.data.get("rows")
                        if isinstance(raw_rows, list) and raw_rows:
                            d_cols, d_rows = sanitize_rows_for_display(raw_rows)
                        else:
                            d_cols, d_rows = [], []
                    q_card_step, q_actions_step = result_cards.query_card(
                        d_rows or [], d_cols or [], int(r.data.get("row_count") or len(d_rows or []))
                    )
                    if q_card_step:
                        preview_card = q_card_step
                    for ab in q_actions_step:
                        if not any(b.label == ab.label or b.payload == ab.payload for b in action_buttons):
                            action_buttons.append(ab)
            elif not r.summary.lower().startswith("opening "):
                step_descriptions.append(r.summary)

        # Check if any step referenced a case
        cid_str = None
        if r.data and "case_id" in r.data and r.data["case_id"]:
            cid_str = str(r.data["case_id"])
            case_refs.append(f"#{short_case_ref(cid_str)}")

        # The plan's view becomes a button; with a case, to that case
        if r.view:
            brief = next((b for b in briefs if str(b.case_id) == cid_str), None)
            button = result_cards.view_button(r.view, cid_str, brief)
            if not any(b.label == button.label or b.payload == button.payload for b in action_buttons):
                action_buttons.append(button.model_copy(update={"isPrimary": not action_buttons}))

        # Check if a proposal was drafted (collect all draft/notice cards, up to 3)
        if (
            r.intent in (Intent.draft_reply, Intent.compose_mail, Intent.show_drafts, Intent.chase_now)
            and r.data
            and "approval_ids" in r.data
            and len(draft_cards) < 3
        ):
            approval_ids = r.data.get("approval_ids", [])
            prefer_contractor = bool(plan and plan.to_contractor)
            if r.data.get("batch_items") is not None or r.data.get("bulk_items") is not None:
                for aid in approval_ids:
                    if len(draft_cards) >= 3:
                        break
                    resolved_card = _resolve_draft_card(engine, approval_ids=[aid], prefer_contractor=prefer_contractor)
                    if resolved_card:
                        dedup_key = resolved_card.actionId or resolved_card.caseId or f"draft-{len(draft_cards)}"
                        if dedup_key not in seen_draft_keys:
                            seen_draft_keys.add(dedup_key)
                            draft_cards.append(resolved_card)
            else:
                resolved_card = _resolve_draft_card(
                    engine, approval_ids=approval_ids, prefer_contractor=prefer_contractor
                )
                if resolved_card:
                    dedup_key = resolved_card.actionId or resolved_card.caseId or f"draft-{len(draft_cards)}"
                    if dedup_key not in seen_draft_keys:
                        seen_draft_keys.add(dedup_key)
                        draft_cards.append(resolved_card)

        if r.intent == Intent.create_task and r.data and r.data.get("calendar_prompt"):
            cal_prompt = str(r.data["calendar_prompt"])
            if not any(b.payload == cal_prompt for b in action_buttons):
                action_buttons.append(
                    ActionButtonData(
                        label="Add to Google Calendar",
                        actionType="query",
                        payload=cal_prompt,
                        isPrimary=False,
                    )
                )

        if r.data and isinstance(r.data.get("batch_items") or r.data.get("bulk_items"), list):
            batch_items = r.data.get("batch_items") or r.data.get("bulk_items") or []
            view_all_url = str(r.data.get("view_all_url") or "")
            view_all_label = str(r.data.get("view_all_label") or f"Open all {len(batch_items)} in Inbox")
            if batch_items and view_all_url and not any(b.payload == view_all_url for b in action_buttons):
                action_buttons.append(
                    ActionButtonData(
                        label=view_all_label,
                        actionType="navigate",
                        payload=view_all_url,
                        isPrimary=True,
                    )
                )
            for b_item in batch_items:
                if not isinstance(b_item, dict):
                    continue
                b_cid = b_item.get("case_id") or b_item.get("id")
                b_lbl = str(b_item.get("label") or "").strip()
                target_url = str(b_item.get("view_url") or (f"/inbox?thread=case-{b_cid}" if b_cid else ""))
                if not target_url or not b_lbl:
                    continue
                if not any(b.payload == target_url for b in action_buttons):
                    action_buttons.append(
                        ActionButtonData(
                            label=f"Open: {b_lbl[:34]}",
                            actionType="navigate",
                            payload=target_url,
                            isPrimary=False,
                        )
                    )

        # Check for case status snapshot card
        if r.intent == Intent.case_status and r.data and not preview_card and not draft_cards:
            status_cid = r.data.get("case_id") or cid_str
            unit_lbl_step = r.summary.split(":")[0] if ":" in r.summary and len(r.summary.split(":")[0]) < 80 else ""
            preview_card = PreviewCardData(
                type="case_summary",
                badgeLabel="TICKET",
                unitLabel=unit_lbl_step,
                title=f"Ticket #{short_case_ref(str(status_cid))} · {unit_lbl_step}" if status_cid else unit_lbl_step,
                body=_clean_card_body(r.data.get("summary", r.summary)),
                status=r.data.get("state", "open").replace("_", " "),
                caseId=str(status_cid) if status_cid else None,
                targetUrl=f"/maintenance?ticket={status_cid}" if status_cid else "/maintenance",
            )

    document_cards, document_buttons, document_sources = result_cards.documents(
        [r.data for r in results if r.intent in (Intent.find_document, Intent.read_document) and r.data]
    )
    action_buttons.extend(document_buttons)
    sources.extend(s for s in with_links(engine, company_id, document_sources) if s not in sources)

    if draft_cards:
        urgency_rank = {str(b.case_id): idx for idx, b in enumerate(briefs)}
        draft_cards.sort(key=lambda c: urgency_rank.get(c.caseId or "", 999))
        preview_card = draft_cards[0]

    if dropped_warnings and (
        not ans_text or ans_text.strip() in ["I need more detail", "Something went wrong with that step."]
    ):
        ans_text = "**Action Notice:**\n\n" + "\n".join(dropped_warnings)
    if any(not r.ok and r.summary in (NOT_FOUND, NOT_SHOWN, NEED_DETAIL) for r in results):
        choice = verify.which_one(_candidates(entities, briefs), detect_language(req.query))
        ans_text = f"{ans_text}\n\n{choice}".strip() if choice else ans_text

    preview_cards_list: list[PreviewCardData] = (
        list(draft_cards) if draft_cards else ([preview_card] if preview_card else document_cards)
    )
    preview_card = preview_card or (preview_cards_list[0] if preview_cards_list else None)

    is_nl_query = detect_language(req.query) == "nl"
    in_scope = plan is not None and plan.in_scope
    total_open_count = portfolio.total_open or len(briefs)
    shown = _chosen_cases(engine, company_id, plan.show_cases, briefs, entities) if plan and in_scope else []
    if shown and not preview_cards_list:
        with Session(engine) as card_session:
            preview_cards_list = [
                result_cards.case_card(card_session, company_id, b, _clean_card_body(b.summary or ""))
                for b in shown
            ]
        preview_card = preview_cards_list[0]
        action_buttons.append(result_cards.case_button(shown, total_open_count))
    if in_scope and plan is not None and not draft_cards:
        if plan.list_cases:
            listed = _chosen_cases(engine, company_id, plan.list_cases, briefs, entities)
            listed_buttons = result_cards.thread_link_buttons(listed, exclude_ids=frozenset(b.case_id for b in shown))
            action_buttons.extend(
                b for b in listed_buttons if all(existing.payload != b.payload for existing in action_buttons)
            )
        if plan.ask_options:
            ask_btns = result_cards.ask_option_buttons(plan.ask_options, primary_first=True)
            if ask_btns:
                demoted = [b.model_copy(update={"isPrimary": False}) for b in action_buttons]
                action_buttons = [
                    *ask_btns,
                    *(b for b in demoted if all(a.payload != b.payload for a in ask_btns)),
                ]
    if in_scope and plan is not None and plan.show_quotes and not preview_cards_list:
        with Session(engine) as quote_session:
            quote_list, quote_buttons = result_cards.quote_cards(quote_session, company_id)
        if quote_list:
            preview_cards_list, preview_card = quote_list, quote_list[0]
            action_buttons.extend(b for b in quote_buttons if all(a.payload != b.payload for a in action_buttons))

    # Ensure answer text clearly introduces single or multiple draft cards without dumping duplicate Draft 1 blocks
    draft_msg_cards = [c for c in preview_cards_list if c.type == "draft_message"]
    draft_or_notice_cards = [c for c in preview_cards_list if c.type in ("draft_message", "notice")]
    details_removed_note = (
        "\n\nContact, bank or payment details and links in your request were removed before drafting."
        if "Contact, bank or payment details" in ans_text
        else ""
    )

    has_bulk_result = any(
        r.data and (r.data.get("batch_items") is not None or r.data.get("bulk_items") is not None) for r in results
    )
    if not has_bulk_result and len(draft_or_notice_cards) > 1 and draft_msg_cards:
        bullet_lines = []
        for d_card in draft_or_notice_cards:
            unit_name = d_card.unitLabel or d_card.recipient or d_card.title or "Thread"
            if d_card.type == "draft_message":
                chan_label = "WhatsApp" if (d_card.channel or "").lower() == "whatsapp" else "Gmail"
                bullet_lines.append(f"• **{unit_name}** ({chan_label})")
            else:
                bullet_lines.append(
                    f"• **{unit_name}** ({'Melding — bekijk in Inbox' if is_nl_query else 'Notice — review in Inbox'})"
                )
        n_d = len(draft_msg_cards)
        if is_nl_query:
            noun_nl = "conceptantwoord" if n_d == 1 else "conceptantwoorden"
            verb_nl = "staat" if n_d == 1 else "staan"
            ans_text = (
                f"Hier {verb_nl} de {n_d} {noun_nl} klaar voor uw beoordeling:\n\n"
                + "\n".join(bullet_lines)
                + "\n\nControleer elk concept en klik hieronder op **Accept and send**."
                + details_removed_note
            )
        else:
            noun = "reply" if n_d == 1 else "replies"
            ans_text = (
                f"Here {'is' if n_d == 1 else 'are'} the {n_d} draft {noun} ready for your review:\n\n"
                + "\n".join(bullet_lines)
                + "\n\nReview each draft and tap **Accept and send** below."
                + details_removed_note
            )
    elif (
        not has_bulk_result and len(draft_msg_cards) == 1 and (not ans_text or "Draft 1:" in ans_text)
    ):  # the card shows the drafts
        target_name = (
            draft_msg_cards[0].unitLabel
            or draft_msg_cards[0].recipient
            or ("dit gesprek" if is_nl_query else "this thread")
        )
        if result_cards.new_mail_only(results):
            ans_text = result_cards.compose_sentence(draft_msg_cards[0], nl=is_nl_query) + details_removed_note
        elif (
            plan and any(s.intent == Intent.show_drafts for s in plan.steps) and "reply drafted" not in ans_text.lower()
        ):
            if is_nl_query:
                ans_text = (
                    f"Hier is het conceptantwoord voor **{target_name}**. "
                    "U kunt het bericht bekijken en hieronder op **Accept and send** klikken." + details_removed_note
                )
            else:
                ans_text = (
                    f"Here is the draft reply waiting for **{target_name}**. "
                    "You can review the message and tap **Accept and send** below." + details_removed_note
                )
        else:
            if is_nl_query:
                ans_text = (
                    f"Ik heb een conceptantwoord klaargezet voor **{target_name}**. "
                    "U kunt het bericht bekijken en hieronder op **Accept and send** klikken." + details_removed_note
                )
            else:
                ans_text = (
                    f"I have prepared a draft reply for **{target_name}**. "
                    "You can review the message and tap **Accept and send** below." + details_removed_note
                )

    if plan and plan.reply_all and any(c.replyAllCc for c in draft_msg_cards):
        ans_text = f"{REPLY_ALL_HINT}\n\n{ans_text}"
    if any(r.ok and r.data and r.data.get("includes_chat") for r in results):
        ans_text = f"{FROM_CHAT_NOTE}\n\n{ans_text}"
    if any(r.ok and r.data and r.data.get("from_earlier") for r in results):
        ans_text = f"{FROM_EARLIER_NOTE}\n\n{ans_text}"
    if any(r.ok and r.data and r.data.get("includes_lookup") for r in results):
        ans_text = f"{FROM_LOOKUP_NOTE}\n\n{ans_text}"

    if len(draft_msg_cards) == 1:
        asked = plan.channel if plan else None
        note = result_cards.channel_note(asked, draft_msg_cards[0].channel, draft_msg_cards[0].recipient)
        if note:
            ans_text = f"{note}\n\n{ans_text}"

    # Filter out duplicate Approvals button if a draft card is already shown (draft card has Accept and send)
    if draft_msg_cards:
        action_buttons = [b for b in action_buttons if "approval" not in b.label.lower()]

    target_cards = preview_cards_list if preview_cards_list else ([preview_card] if preview_card else [])
    if not action_buttons and not draft_msg_cards:
        action_buttons.extend(
            result_cards.clarification_buttons(
                req.query,
                results,
                entities,
                ans_text,
                has_draft_or_data=bool(draft_msg_cards or target_cards),
            )
        )

    step_descriptions = display_steps(step_descriptions, has_draft_card=bool(draft_msg_cards))

    suggested_action = action_buttons[0].label if action_buttons else None

    if is_only_open_view and action_buttons:
        label = action_buttons[0].label
        ans_text = f"Gebruik de knop hieronder: {label}." if is_nl_query else f"Use the button below: {label}."
    elif not _clean_executive_answer(ans_text).strip() and preview_cards_list:  # cards without a sentence
        count = len(preview_cards_list)
        if is_nl_query:
            ans_text = "Hier is de zaak." if count == 1 else f"Hier zijn de {count} zaken."
        else:
            ans_text = "Here is the case." if count == 1 else f"Here are the {count} cases."
    if plan and in_scope and plan.not_matched:
        draft_ok = any(r.ok and r.intent in (Intent.compose_mail, Intent.draft_reply) for r in results)
        unmatched_names = [name for name in plan.not_matched if not (draft_ok and "@" in name)]
        if unmatched_names:
            note = _unmatched(engine, company_id, unmatched_names, is_nl_query, req.query)
            ans_text = f"{ans_text}\n\n{note}".strip()

    # Build polymorphic AssistantCardData list and 3 safe, executable workflow suggestions
    step_suggestions: list[str] = []
    for r in results:
        if r.data and "pending_checkpoint" in r.data:
            focus_updates["pending_checkpoint"] = r.data["pending_checkpoint"]
        elif r.data and "pending_bulk_draft" in r.data:
            focus_updates["pending_checkpoint"] = r.data["pending_bulk_draft"]
        if r.data and isinstance(r.data.get("suggestions"), list):
            step_suggestions = [str(s).strip() for s in r.data["suggestions"] if str(s).strip()]

    raw_suggestions = step_suggestions or (
        [s.strip() for s in plan.suggestions if s.strip()] if (plan and getattr(plan, "suggestions", None)) else []
    )
    suggestions = result_cards.suggestions(raw_suggestions, target_cards)
    cards_list = build_cards_list(target_cards)

    if rest_at is not None and len(segments) > 1:  # the API layer's answers go around the run_plan one, in plan order
        before, after = segments[:rest_at], segments[rest_at + 1 :]
        rest = Segment(_clean_executive_answer(ans_text), cards_list, action_buttons, step_descriptions, preview_card)
        whole = merge([*before, rest, *after])
        ans_text, cards_list, action_buttons, step_descriptions = whole.text, whole.cards, whole.actions, whole.steps
        preview_card, target_cards = whole.preview_card, [*preview_cards(before), *target_cards, *preview_cards(after)]
        suggested_action = action_buttons[0].label if action_buttons else None

    pending_followup: dict[str, Any] | None = None
    for r in results:
        if r.data and isinstance(r.data.get("followup"), dict):
            pending_followup = {**r.data["followup"], "question": ans_text[:400]}
            break
        if r.data and r.data.get("needs_recipient"):
            pending_followup = {
                "intent": r.intent.value,
                "question": ans_text[:400],
                "original_query": req.query[:400],
                "case_id": r.data.get("case_id"),
                "person": r.data.get("person_name"),
                "options": [b.label for b in action_buttons if b.actionType == "query"][:4],
            }
            break
    if (
        pending_followup is None
        and not draft_msg_cards
        and (preview_card is None or preview_card.type not in ("memory_item", "calendar_item", "draft_message"))
        and (
            (plan and any(s.intent is Intent.clarify for s in plan.steps))
            or bool(plan and plan.ask_options)
            or (ans_text.rstrip().endswith("?") and not any(r.data and r.data.get("approval_ids") for r in results))
        )
    ):
        pending_followup = {
            "intent": plan.steps[0].intent.value if (plan and plan.steps) else "clarify",
            "question": ans_text[:400],
            "original_query": req.query[:400],
            "options": [b.label for b in action_buttons if b.actionType == "query"][:4],
            "case_id": str(open_case_id) if open_case_id else None,
        }
    focus_updates["pending_followup"] = pending_followup

    log.info("api.superagent.timings", conversation_id=str(conv_id), turn_id=str(turn_id), **timer.final())

    return _finish_agent_response(
        engine=engine,
        conv_id=conv_id,
        req=req,
        ans_text=ans_text,
        case_refs=case_refs,
        suggested_action=suggested_action,
        action_buttons=action_buttons,
        step_descriptions=step_descriptions,
        preview_card=preview_card,
        cards_list=cards_list,
        pipeline_stage=pipeline_stage,
        fallback_reason=fallback_reason,
        suggestions=suggestions,
        now=now,
        briefs=briefs,
        preview_cards=target_cards,
        turn_id=turn_id,
        sources=sources,
        open_case_id=open_case_id,
        user_turn_id=user_turn_id,
        started_at=now,
        focus_updates=focus_updates or None,
    )


@router.get("/conversations", response_model=ConversationListResponse, summary="List Super Agent Conversation Threads")
def list_conversations(
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> ConversationListResponse:
    with Session(engine) as session:
        company_id = principal.company_id

        now = datetime.now(UTC)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday_start = today_start - timedelta(days=1)

        convs = list(
            session.scalars(
                select(AgentConversation)
                .where(
                    AgentConversation.company_id == company_id,
                    AgentConversation.owner_id == principal.owner_id,
                    AgentConversation.hidden_at.is_(None),
                )
                .order_by(AgentConversation.pinned.desc(), AgentConversation.last_turn_at.desc())
                .limit(50)
            ).all()
        )

        items = []
        for c in convs:
            t_at = c.last_turn_at if c.last_turn_at.tzinfo else c.last_turn_at.replace(tzinfo=UTC)
            if t_at >= today_start:
                bucket = "Today"
            elif t_at >= yesterday_start:
                bucket = "Yesterday"
            else:
                bucket = "Earlier"

            snippet = c.summary or ""
            if not snippet:
                last_turn = session.scalars(
                    select(AgentTurn)
                    .where(AgentTurn.conversation_id == c.id, AgentTurn.answer.is_not(None))
                    .order_by(AgentTurn.created_at.desc())
                    .limit(1)
                ).first()
                if last_turn and last_turn.answer:
                    clean = re.sub(r"[#*`]", "", last_turn.answer).strip().splitlines()[0]
                    snippet = clean[:80]

            items.append(
                ConversationSummaryItem(
                    id=str(c.id),
                    title=c.title or "Conversation",
                    last_turn_at=c.last_turn_at.isoformat(),
                    snippet=snippet or "No messages yet",
                    pinned=bool(c.pinned),
                    time_bucket=bucket,
                )
            )
        return ConversationListResponse(conversations=items)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
    summary="Replay Stored Conversation Turns",
)
def get_conversation_detail(
    conversation_id: str,
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> ConversationDetailResponse:
    with Session(engine) as session:
        try:
            cid = UUID(conversation_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid conversation UUID") from None

        conv = _owned_conversation(session, principal, cid)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")

        turns_db = list(
            session.scalars(
                select(AgentTurn)
                .where(AgentTurn.company_id == principal.company_id, AgentTurn.conversation_id == cid)
                .order_by(AgentTurn.created_at.asc(), AgentTurn.answer.is_not(None).asc(), AgentTurn.id.asc())
            ).all()
        )

        replay_items = []
        for t in turns_db:
            res_dict: dict[str, Any] = t.results if isinstance(t.results, dict) else {}
            sender = "assistant" if t.answer else "user"
            text = t.answer if t.answer else t.text
            cards_raw = res_dict.get("cards") or []
            preview_raw = res_dict.get("previewCard")
            preview_cards_raw = res_dict.get("previewCards") or ([preview_raw] if preview_raw else [])
            actions_raw = res_dict.get("actions") or []
            steps_raw = res_dict.get("steps") or []
            prompts_raw = res_dict.get("suggestedPrompts") or []
            sources_raw = res_dict.get("sources") or []

            replay_items.append(
                TurnReplayItem(
                    id=str(t.id),
                    sender=sender,
                    text=text or "",
                    timestamp=to_local(t.created_at).strftime("%H:%M") if t.created_at else "",
                    steps=steps_raw,
                    previewCard=PreviewCardData.model_validate(preview_raw) if preview_raw else None,
                    previewCards=[PreviewCardData.model_validate(pc) for pc in preview_cards_raw if pc],
                    cards=[AssistantCardData.model_validate(card_it) for card_it in cards_raw] if cards_raw else [],
                    actions=[ActionButtonData.model_validate(act_it) for act_it in actions_raw] if actions_raw else [],
                    suggestedPrompts=prompts_raw,
                    sources=with_trust([Source.model_validate(s) for s in sources_raw if s]),
                )
            )

        return ConversationDetailResponse(
            id=str(conv.id),
            title=conv.title or "Conversation",
            pinned=bool(conv.pinned),
            last_turn_at=conv.last_turn_at.isoformat(),
            focus_state=conv.focus_state or {},
            turns=replay_items,
        )


@router.patch("/conversations/{conversation_id}", summary="Rename, Pin or Hide Thread")
def update_conversation(
    conversation_id: str,
    req: UpdateConversationRequest,
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> dict[str, Any]:
    with Session(engine) as session:
        try:
            cid = UUID(conversation_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid conversation UUID") from None

        conv = _owned_conversation(session, principal, cid)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")

        if req.title is not None:
            conv.title = req.title.strip()
        if req.pinned is not None:
            conv.pinned = req.pinned
        if req.hidden is True:
            conv.hidden_at = datetime.now(UTC)
        elif req.hidden is False:
            conv.hidden_at = None

        session.commit()
        return {
            "ok": True,
            "id": str(conv.id),
            "title": conv.title,
            "pinned": conv.pinned,
            "hidden": bool(conv.hidden_at),
        }
