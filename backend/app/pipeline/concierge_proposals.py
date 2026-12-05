"""Concierge `draft_reply` (steerable since amendment 2026-10-22): a reply draft for the case's latest inbound message.

The owner's own message (never the planner's `text`) is sanitised into guidance for the proposer. A message
without a proposal goes through the propose stage; on a turn, a pending reply draft is superseded and a decided one
gets a fresh draft (`redraft`), keyed by turn and step so a retry returns the same revision. The result quotes the
drafts (capped, output-guard flags) and points at the approval: only the owner's approve click can lead to a send.
Nothing here takes a recipient from the plan, the guidance or tenant text; the sender resolves it from the DB.
"""

import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from rapidfuzz import fuzz
from sqlalchemy import Engine, inspect, select
from sqlalchemy.orm import Session

from app.contracts import ActionType, Category, Channel, Direction, Intent, PlanStep, ReplyDraftPayload, Urgency
from app.contracts.sourced_answer import Source
from app.core.language import detect_language
from app.db.enums import ActionStatus, ApprovalStatus, DocLinkKind, PersonKind
from app.db.models import (
    ActionRow,
    Approval,
    Case,
    CaseLink,
    ChannelIdentity,
    DocumentLink,
    DocumentRow,
    MessageRow,
    Person,
    UnderstandingRow,
    Unit,
)
from app.llm.agents.enhance_style import ENHANCE_STYLE, ENHANCE_STYLE_LOOKUP, enhance_style_prompt
from app.llm.calls import CallContext, run_agent
from app.llm.embeddings import build_embedder
from app.pipeline import approvals, case_repo, concierge_entities, concierge_pending, enhance, propose, redraft
from app.pipeline.concierge_base import NEED_DETAIL, Ctx, StepResult, choices, failed, log_change
from app.pipeline.concierge_sanitize import sanitize, shown_name
from app.pipeline.draft_guidance import (
    READY,
    Guidance,
    draft_views,
    drafted_summary,
    guidance_for,
    redraft_key,
    turn_prefix,
)
from app.pipeline.named_records import people_matching

NOTHING_TO_REPLY = "nothing to reply to on that case"
NOT_UNDERSTOOD = (
    "I'm still reading through the latest message on that case — check back in a moment and I'll have it ready."
)
NO_REPLY_NEEDED = (
    "Good news — the latest message on that case doesn't look like it needs a reply, so I held off on drafting one. "
    "Let me know if you'd still like to start a fresh email!"
)
ALREADY_WAITING = f"There's already a reply waiting for your approval on that thread. {READY}"
ALREADY_DECIDED = "It looks like the latest message on that case was already handled and decided."
HELD = "I held the draft for your review (paused or flagged). Take a quick look at the case before replying."
PROPOSER_FAILED = (
    "I couldn't put together a draft right now — a notice is waiting in Approvals so you can handle it directly."
)
DRAFTED = f"Done — I've put together a draft reply for you below. {READY}"
REDRAFTED = f"Updated! Here's the new draft replacing the previous pending one. {READY}"
FRESH_DRAFT = (
    f"Since the earlier reply on that thread was already decided, I drafted a fresh follow-up for you below. {READY}"
)
EXISTING_DRAFT_PROMPT = (
    "Your drafted reply is already waiting below for approval. Tell me what you'd like changed "
    "(e.g. 'make it shorter' or 'mention the lease clause') and I'll update it."
)


NOT_REDRAFTED = "I did not create a new draft ({reason}). Nothing was changed."
OTHER_WAITING = (
    "No reply draft is waiting for that case; another proposal for it (such as an escalation) is in Approvals."
)


def _latest_inbound(session: Session, ctx: Ctx, case_id: UUID) -> UUID | None:
    return session.scalar(
        select(MessageRow.id)
        .join(CaseLink, CaseLink.message_id == MessageRow.id)
        .where(
            CaseLink.company_id == ctx.company_id,
            CaseLink.case_id == case_id,
            MessageRow.company_id == ctx.company_id,
            MessageRow.direction == Direction.inbound,
        )
        .order_by(MessageRow.sent_at.desc(), MessageRow.id.desc())
        .limit(1)
    )


def _message_actions(session: Session, ctx: Ctx, message_id: UUID) -> list[ActionRow]:
    q = select(ActionRow).where(ActionRow.company_id == ctx.company_id, ActionRow.context_ref.contains([message_id]))
    return list(session.scalars(q))


def _understood(session: Session, ctx: Ctx, message_id: UUID) -> bool:
    q = select(UnderstandingRow.id).where(
        UnderstandingRow.company_id == ctx.company_id, UnderstandingRow.message_id == message_id
    )
    return session.scalar(q) is not None


def _no_approval_text(session: Session, ctx: Ctx, message_id: UUID, actions: Sequence[ActionRow]) -> str:
    if not actions:
        return NO_REPLY_NEEDED if _understood(session, ctx, message_id) else NOT_UNDERSTOOD
    if any(a.status in (ActionStatus.paused, ActionStatus.exception) for a in actions):
        return HELD
    return ALREADY_DECIDED


def _pending_ids(session: Session, ctx: Ctx, actions: Sequence[ActionRow]) -> list[UUID]:
    if not actions:
        return []
    q = select(Approval.id).where(
        Approval.company_id == ctx.company_id,
        Approval.action_id.in_([a.id for a in actions]),
        Approval.status == ApprovalStatus.pending,
    )
    return list(session.scalars(q))


def _reply_of(
    session: Session, ctx: Ctx, approval_ids: Sequence[UUID], action_type: ActionType = ActionType.reply_draft
) -> tuple[UUID, int, tuple[str, ...]] | None:
    """The approval, draft version and variants of the draft among the approvals."""
    row = session.execute(
        select(Approval.id, ActionRow.draft_version, ActionRow.payload)
        .join(Approval, Approval.action_id == ActionRow.id)
        .where(
            Approval.company_id == ctx.company_id,
            ActionRow.company_id == ctx.company_id,
            Approval.id.in_(approval_ids),
            ActionRow.type == action_type,
        )
        .limit(1)
    ).first()
    if row is None:
        return None
    return row[0], row[1], tuple(str(v) for v in (row[2] or {}).get("body_variants") or ())


def _contractor_label(session: Session, company_id: UUID, actions: Sequence[ActionRow], approval_id: UUID) -> str:
    """Resolve the real contractor name for a request_contractor approval instead of hardcoding a placeholder."""
    action = session.scalar(
        select(ActionRow)
        .join(Approval, Approval.action_id == ActionRow.id)
        .where(
            Approval.company_id == company_id,
            ActionRow.company_id == company_id,
            Approval.id == approval_id,
            ActionRow.type == ActionType.request_contractor,
        )
        .limit(1)
    )
    if action is None:
        action = next((a for a in actions if a.type == ActionType.request_contractor), None)
    if action and isinstance(action.payload, dict):
        cp_id = action.payload.get("contractor_person_id")
        if cp_id:
            try:
                person = session.get(Person, cp_id if isinstance(cp_id, UUID) else UUID(str(cp_id)))
                if person is not None and person.company_id == company_id and person.display_name:
                    return f"contractor {person.display_name}"
            except (ValueError, TypeError):
                pass
        if action.payload.get("assigned_to_name"):
            return f"contractor {action.payload['assigned_to_name']}"
    return "the assigned contractor"


def _source(ctx: Ctx, message_id: UUID) -> str:
    loaded = propose.load_message(ctx.engine, message_id, embedder=build_embedder(ctx.settings))
    return loaded.source if loaded else ""


def _linked_sources(ctx: Ctx, items: Sequence[Source]) -> list[dict[str, Any]]:
    deduped: list[Source] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        key = (item.kind, item.ref)
        if key not in seen:
            seen.add(key)
            deduped.append(item)
    return [s.model_dump(mode="json") for s in deduped]


def _data(step: PlanStep, approvals: Sequence[UUID], version: int | None, views: list[dict[str, Any]],
          guidance: Guidance, superseded: UUID | None = None) -> dict[str, Any]:  # fmt: skip
    return {
        "approval_ids": [str(a) for a in approvals],
        "case_id": str(step.case_id),
        "draft_version": version,
        "drafts": views,
        "details_removed": guidance.redacted,
        "superseded_approval_id": str(superseded) if superseded else None,
    }


_VAGUE_FILLER = frozenset(
    {
        "a",
        "an",
        "and",
        "alsjeblieft",
        "aub",
        "better",
        "beter",
        "can",
        "concept",
        "de",
        "deze",
        "dit",
        "do",
        "draft",
        "edit",
        "email",
        "enhance",
        "fix",
        "for",
        "het",
        "improve",
        "it",
        "kun",
        "je",
        "maak",
        "mail",
        "make",
        "me",
        "message",
        "bericht",
        "pas",
        "aan",
        "please",
        "polish",
        "reply",
        "the",
        "this",
        "to",
        "update",
        "verbeter",
        "you",
    }
)


_EXPLICIT_REDRAFT_RE = re.compile(r"\b(?:redraft|rewrite|rephrase|reword|herschrijf)\b", re.IGNORECASE)


def is_vague_edit(question: str | None) -> bool:
    """True when an edit request gives only generic polish/improve words with no concrete direction."""
    tokens = re.findall(r"[a-zA-Z0-9\u00C0-\u024F]+", (question or "").casefold())
    if not tokens:
        return False
    return all(tok in _VAGUE_FILLER for tok in tokens)


def _merge_cc_followup(ctx: Ctx, step: PlanStep) -> tuple[str, UUID | None, bool]:
    """Combine a CC/BCC disambiguation answer with the original request from `ctx.pending_followup`."""
    words = (ctx.question or "").strip()
    case_id = step.case_id
    skip_copy = _SKIP_COPY_RE.search(words) is not None
    followup = ctx.pending_followup if isinstance(ctx.pending_followup, dict) else None
    if followup and followup.get("reason") == "cc_disambig":
        orig = str(followup.get("original_query") or "").strip()
        if case_id is None and followup.get("case_id"):
            try:
                case_id = UUID(str(followup["case_id"]))
            except (ValueError, TypeError):
                case_id = None
        if orig:
            cleaned_orig = _NAME_COPY_SEGMENT_RE.sub(" ", _ADD_COPY_NAME_RE.sub(" ", orig))
            cleaned_orig = " ".join(cleaned_orig.split())
            if skip_copy or re.search(r"\bwithout\s+(?:cc|bcc)\b", words, re.IGNORECASE):
                return cleaned_orig, case_id, True
            kind = str(followup.get("copy_kind") or "cc").lower()
            answer = re.sub(r"^\s*(?:cc|bcc)\s*[:=]?\s*", "", words, flags=re.IGNORECASE).strip()
            merged = f"{cleaned_orig} add {answer} as {kind}".strip() if answer else cleaned_orig
            return merged, case_id, False
    return words, case_id, skip_copy


def draft_reply(ctx: Ctx, step: PlanStep) -> StepResult:
    """The case's latest inbound message is the one answered. The summary says honestly what happened and quotes the
    drafts; `data` carries the approval id(s) for approve/edit in the SPA."""
    effective_words, effective_case_id, skip_copy = _merge_cc_followup(ctx, step)
    if effective_case_id is None:
        if (step.text or "").strip():
            from app.pipeline.concierge_bulk_drafts import draft_bulk

            return draft_bulk(ctx, step)
        return failed(step, NEED_DETAIL)
    step_for_case = (
        step if effective_case_id == step.case_id else step.model_copy(update={"case_id": effective_case_id})
    )
    with Session(ctx.engine) as session:
        message_id = _latest_inbound(session, ctx, effective_case_id)
        cc_addrs, bcc_addrs, stripped_words, copy_issue, copy_opts = _resolve_copy_details(
            session, ctx.company_id, effective_words, only_known_emails=True
        )
        if copy_issue and not skip_copy:
            copy_kind = "bcc" if "BCC" in copy_issue else "cc"
            return _ask(
                step_for_case,
                copy_issue,
                clarify_options=copy_opts,
                followup={
                    "intent": Intent.draft_reply.value,
                    "reason": "cc_disambig",
                    "copy_kind": copy_kind,
                    "original_query": effective_words,
                    "case_id": str(effective_case_id),
                    "options": copy_opts,
                },
            )
        if message_id is None:
            compose_row = session.execute(
                select(ActionRow, Approval.id)
                .join(Approval, Approval.action_id == ActionRow.id)
                .where(
                    ActionRow.company_id == ctx.company_id,
                    ActionRow.case_id == effective_case_id,
                    ActionRow.type == ActionType.reply_draft,
                    ActionRow.status == ActionStatus.pending_approval,
                    Approval.company_id == ctx.company_id,
                    Approval.status == ApprovalStatus.pending,
                )
                .order_by(ActionRow.draft_version.desc(), ActionRow.id.desc())
                .limit(1)
            ).first()
            if compose_row is None or not (compose_row[0].payload or {}).get("compose"):
                return failed(step_for_case, NOTHING_TO_REPLY)
            c_action, c_approval_id = compose_row
            c_variants = tuple(str(v) for v in ((c_action.payload or {}).get("body_variants") or ()))
            c_version = c_action.draft_version
            _apply_copy_hints(ctx.engine, ctx.company_id, [c_approval_id], cc_addrs, bcc_addrs)
            wants_change = choices(ctx).draft_change or bool(_EXPLICIT_REDRAFT_RE.search(effective_words))
            if not wants_change or is_vague_edit(effective_words):
                views = draft_views(c_variants, "")
                data = _data(step_for_case, [c_approval_id], c_version, views, guidance_for(effective_words))
                return StepResult(
                    step_for_case.intent,
                    True,
                    drafted_summary(EXISTING_DRAFT_PROMPT, views, details_removed=False),
                    data,
                    "approvals",
                )
            enh = enhance.enhance_draft(
                ctx.engine,
                ctx.settings,
                ctx.company_id,
                effective_case_id,
                instruction=stripped_words or effective_words,
                current_text=c_variants[0] if c_variants else "",
            )
            if enh.ok and enh.approval_id is not None:
                _apply_copy_hints(ctx.engine, ctx.company_id, [enh.approval_id], cc_addrs, bcc_addrs)
                views = draft_views(enh.variants, "")
                guidance = guidance_for(effective_words)
                data = _data(step_for_case, [enh.approval_id], enh.draft_version, views, guidance)
                summary = drafted_summary(REDRAFTED, views, details_removed=guidance.redacted)
                return StepResult(step_for_case.intent, True, summary, data, "approvals")
            return failed(step_for_case, enh.problem or NOTHING_TO_REPLY)

        is_contractor = choices(ctx).to_contractor
        if is_contractor:
            actions = _message_actions(session, ctx, message_id)
            if not actions:
                actions = list(
                    session.scalars(
                        select(ActionRow).where(
                            ActionRow.company_id == ctx.company_id,
                            ActionRow.case_id == effective_case_id,
                        )
                    )
                )
            pending_approvals = _pending_ids(session, ctx, actions)
            contractor_reply = (
                _reply_of(session, ctx, pending_approvals, action_type=ActionType.request_contractor)
                if pending_approvals
                else None
            )
            if contractor_reply:
                contractor_lbl = _contractor_label(session, ctx.company_id, actions, contractor_reply[0])
                views = draft_views(contractor_reply[2], _source(ctx, message_id))
                data = {
                    "approval_ids": [str(contractor_reply[0])],
                    "case_id": str(effective_case_id),
                    "draft_version": contractor_reply[1],
                    "drafts": views,
                }
                summary = drafted_summary(
                    f"A work order for {contractor_lbl} is already waiting for your approval. "
                    "Nothing is sent until you approve it in Approvals.",
                    views,
                    details_removed=False,
                )
                return StepResult(step_for_case.intent, True, summary, data, "approvals")

    guidance = guidance_for(effective_words)  # the owner's own message; the plan's text is model output and ignored

    def _finish_reply(res: StepResult) -> StepResult:
        if res.ok and res.data and res.data.get("approval_ids"):
            _apply_copy_hints(ctx.engine, ctx.company_id, res.data["approval_ids"], cc_addrs, bcc_addrs)
        return res

    wants_change = choices(ctx).draft_change or bool(_EXPLICIT_REDRAFT_RE.search(effective_words))
    if ctx.turn_id is not None:
        with Session(ctx.engine) as session:
            state = redraft.message_state(session, ctx.company_id, message_id, ctx.now)
        if (
            state.kind == "pending"
            and state.pending is not None
            and (not wants_change or is_vague_edit(effective_words))
        ):
            views = draft_views(state.current, _source(ctx, message_id))
            data = _data(step_for_case, [state.pending], None, views, guidance)
            summary = drafted_summary(EXISTING_DRAFT_PROMPT, views, details_removed=False)
            return _finish_reply(StepResult(step_for_case.intent, True, summary, data, "approvals"))
        if wants_change and ctx.settings.llm_model != "fake" and state.kind in ("pending", "decided", "no_reply"):
            enh = enhance.enhance_draft(
                ctx.engine,
                ctx.settings,
                ctx.company_id,
                effective_case_id,
                instruction=stripped_words or effective_words,
                current_text=state.current[0] if state.current else "",
                message_id=message_id,
            )
            if enh.ok and enh.approval_id is not None:
                views = draft_views(enh.variants, _source(ctx, message_id))
                data = _data(step_for_case, [enh.approval_id], enh.draft_version, views, guidance)
                data["sources_used"] = list(enh.sources_used)
                summary = drafted_summary(REDRAFTED, views, details_removed=guidance.redacted)
                return _finish_reply(StepResult(step_for_case.intent, True, summary, data, "approvals"))
        if (redrafted := _redraft(ctx, step_for_case, message_id, guidance)) is not None:
            return _finish_reply(redrafted)
    return _finish_reply(_first_draft(ctx, step_for_case, message_id, guidance))


def _first_draft(ctx: Ctx, step: PlanStep, message_id: UUID, guidance: Guidance) -> StepResult:
    """The propose stage (replay-safe per message) with the guidance; on a turn the reply is keyed by turn and step."""
    with Session(ctx.engine) as session:
        before = set(_pending_ids(session, ctx, _message_actions(session, ctx, message_id)))
    key = redraft_key(ctx.turn_id, ctx.step_index) if ctx.turn_id is not None else None
    result = propose.propose_for_message(ctx.engine, ctx.settings, message_id, guidance=guidance.text, key=key)
    log_change(ctx, step)
    with Session(ctx.engine) as session:
        actions = _message_actions(session, ctx, message_id)
        if not result.approval_ids:
            return failed(step, _no_approval_text(session, ctx, message_id, actions))
        reply = _reply_of(session, ctx, result.approval_ids)
    views = draft_views(reply[2], _source(ctx, message_id)) if reply else []
    data = _data(step, result.approval_ids, reply[1] if reply else None, views, guidance)
    if any(a.type is ActionType.notify_owner and a.rationale == propose.FALLBACK_RATIONALE for a in actions):
        return StepResult(step.intent, False, PROPOSER_FAILED, data, "approvals")
    if reply is None:  # only other proposals are live (an escalation; a held reply has no approval)
        held = any(a.status in (ActionStatus.paused, ActionStatus.exception) for a in actions)
        return StepResult(step.intent, False, HELD if held else OTHER_WAITING, data, "approvals")
    headline = ALREADY_WAITING if reply[0] in before else DRAFTED
    summary = drafted_summary(headline, views, details_removed=guidance.redacted)
    return StepResult(step.intent, True, summary, data, "approvals")


def _redraft(ctx: Ctx, step: PlanStep, message_id: UUID, guidance: Guidance) -> StepResult | None:
    """A message that already had a proposal; None when it had none or it is held: the first-draft path reports."""
    turn = ctx.turn_id
    if turn is None:
        return None
    with Session(ctx.engine) as session:
        done = redraft.turn_replay(session, ctx.company_id, turn_prefix(turn), message_id)
        state = redraft.message_state(session, ctx.company_id, message_id, ctx.now)
    req = redraft.Request(
        ctx.company_id,
        message_id,
        guidance.text,
        turn_prefix(turn),
        redraft_key(turn, ctx.step_index),
        ctx.now,
        expected_pending=state.pending,
        expected_latest_reply=state.latest_reply_id,
        enforce_baseline=True,
    )
    if done is not None:  # this turn already drafted for the message: the same revision, no model call
        result = redraft.Redraft(done[0], done[1], _source(ctx, message_id))
        return _redrafted(step, result, guidance, REDRAFTED if done[0].draft_version > 1 else DRAFTED)
    if state.kind == "busy":
        return failed(step, NOT_REDRAFTED.format(reason=redraft.BUSY))
    if state.kind == "pending" and state.pending is not None:
        result = redraft.supersede(ctx.engine, ctx.settings, req, state.pending, state.current)
    elif state.kind in ("decided", "no_reply"):
        result = redraft.fresh(ctx.engine, ctx.settings, req, state.current)
    else:
        return None
    log_change(ctx, step)
    headline = REDRAFTED if result.superseded else FRESH_DRAFT if state.kind == "decided" else DRAFTED
    return _redrafted(step, result, guidance, headline)


def _redrafted(step: PlanStep, result: redraft.Redraft, guidance: Guidance, headline: str) -> StepResult:
    views = draft_views(result.variants, result.source)
    if result.revision is None:
        text = NOT_REDRAFTED.format(reason=result.problem or "held for review")
        summary = drafted_summary(text, views, details_removed=guidance.redacted)
        return StepResult(step.intent, False, summary, _data(step, [], None, views, guidance), None)
    rev = result.revision
    data = _data(step, [rev.approval_id], rev.draft_version, views, guidance, result.superseded)
    summary = drafted_summary(headline, views, details_removed=guidance.redacted)
    return StepResult(step.intent, True, summary, data, "approvals")


def show_drafts(ctx: Ctx, step: PlanStep) -> StepResult:
    """Finds pending reply_draft actions for the case so the frontend can render the in-chat draft card,
    or automatically drafts one via `draft_reply` when missing or only a fallback notice exists."""
    if step.case_id is None:
        return concierge_pending.find(ctx, step)
    pending_approvals: list[UUID] = []
    with Session(ctx.engine) as session:
        message_id = _latest_inbound(session, ctx, step.case_id)
        if message_id is None:
            actions = list(
                session.scalars(
                    select(ActionRow).where(
                        ActionRow.company_id == ctx.company_id,
                        ActionRow.case_id == step.case_id,
                    )
                )
            )
        else:
            actions = _message_actions(session, ctx, message_id)
            if not actions:
                actions = list(
                    session.scalars(
                        select(ActionRow).where(
                            ActionRow.company_id == ctx.company_id,
                            ActionRow.case_id == step.case_id,
                        )
                    )
                )

        pending_approvals = _pending_ids(session, ctx, actions)
        is_contractor = choices(ctx).to_contractor

        reply = None
        if is_contractor and pending_approvals:
            reply = _reply_of(session, ctx, pending_approvals, action_type=ActionType.request_contractor)

        if not reply and pending_approvals:
            reply = _reply_of(session, ctx, pending_approvals, action_type=ActionType.reply_draft)

        if reply:
            contractor_lbl = _contractor_label(session, ctx.company_id, actions, reply[0]) if is_contractor else ""
            views = draft_views(reply[2], _source(ctx, message_id)) if message_id else []
            data = {
                "approval_ids": [str(reply[0])],
                "case_id": str(step.case_id),
                "draft_version": reply[1],
                "drafts": views,
            }
            label = f"work order for {contractor_lbl}" if is_contractor else "reply"
            summary = drafted_summary(
                f"Here is the drafted {label} waiting for your approval.", views, details_removed=False
            )
            return StepResult(step.intent, True, summary, data, None)

        has_fallback_notice = bool(pending_approvals) and message_id is None

    if has_fallback_notice:
        data = {
            "approval_ids": [str(a) for a in pending_approvals],
            "case_id": str(step.case_id),
        }
        return StepResult(step.intent, True, "Here is the pending notice for this case.", data, None)

    if message_id is not None:
        draft_res = draft_reply(ctx, step)
        return StepResult(step.intent, draft_res.ok, draft_res.summary, draft_res.data, None)
    return failed(step, NOTHING_TO_REPLY)


_CONTACT_TYPO_CUTOFF = 80.0
_CONTACT_TYPO_MIN = 5
_ANNOTATION_RE = re.compile(r"\([^)]*\)")
_FREE_EMAIL_TOKENS = frozenset(
    {
        "com",
        "net",
        "org",
        "gov",
        "edu",
        "nl",
        "co",
        "in",
        "uk",
        "de",
        "eu",
        "io",
        "gmail",
        "googlemail",
        "outlook",
        "hotmail",
        "live",
        "yahoo",
        "icloud",
        "proton",
        "protonmail",
        "mail",
        "email",
        "test",
        "example",
    }
)


def _word_tokens(text: str) -> list[str]:
    return re.findall(r"[0-9A-Za-zÀ-ÿ]+", (text or "").casefold())


def _contact_name_parts(display_name: str) -> tuple[list[str], list[str]]:
    """Split display names into required core name tokens and optional suffix/company qualifiers.

    Parenthetical labels such as ``(via Notes)`` are ignored; underscore suffixes such as
    ``Kanak Chougule_Seedicon`` act as disambiguating qualifiers rather than hard blockers.
    """
    no_parens = _ANNOTATION_RE.sub(" ", display_name or "")
    if "_" in no_parens:
        head, tail = no_parens.split("_", 1)
        core = _word_tokens(head)
        qual = _word_tokens(tail)
        return (core, qual) if core else (qual, [])
    return _word_tokens(no_parens), []


def _token_in_words(part: str, word_toks: Sequence[str]) -> bool:
    if part in word_toks:
        return True
    if len(part) < _CONTACT_TYPO_MIN:
        return False
    return any(len(w) >= _CONTACT_TYPO_MIN and fuzz.ratio(part, w) >= _CONTACT_TYPO_CUTOFF for w in word_toks)


def _says(words: str, name: str) -> bool:
    """The full name as whole words ("Jan" is not named by "January")."""
    return re.search(rf"(?<!\w){re.escape(name.casefold())}(?!\w)", words.casefold()) is not None


def _email_hint_tokens(email_addr: str | None) -> list[str]:
    if not email_addr or "@" not in email_addr:
        return []
    return [tok for tok in _word_tokens(email_addr) if len(tok) >= 3 and tok not in _FREE_EMAIL_TOKENS]


def _contact_match_rank(
    words: str, person: Person, email_addr: str | None = None
) -> tuple[int, int, int, int] | None:
    """Score how specifically `words` names `person`; None if core name tokens are missing."""
    core_parts, qual_parts = _contact_name_parts(person.display_name)
    if not core_parts:
        return None
    word_toks = _word_tokens(words)
    exact = 1 if _says(words, person.display_name) else 0
    if not exact and not all(_token_in_words(part, word_toks) for part in core_parts):
        return None
    qual_hits = sum(1 for qual in qual_parts if _token_in_words(qual, word_toks))
    domain_hits = sum(1 for tok in _email_hint_tokens(email_addr) if _token_in_words(tok, word_toks))
    has_email = 1 if email_addr else 0
    return (exact, qual_hits, domain_hits, has_email)


def _ranked_contacts(
    session: Session,
    company_id: UUID,
    words: str,
    *,
    picked: str | None = None,
    allow_other: bool = False,
) -> list[Person]:
    """Return all distinct contacts matching `words`, keeping the best match per name family."""
    ids: list[UUID] = [e.id for e in concierge_entities.resolve_entities(session, company_id, words, limit=20).people]
    if picked and picked.strip() and picked.strip().casefold() not in words.casefold():
        for e in concierge_entities.resolve_entities(session, company_id, picked, limit=10).people:
            if e.id not in ids:
                ids.append(e.id)
    found = list(session.scalars(select(Person).where(Person.company_id == company_id, Person.id.in_(ids))))
    if not found:
        # Underscore-joined names (e.g. `Chougule_Seedicon`) can miss resolve_entities word-splitting
        # when the owner omits the first name token; scan company contacts cleanly.
        found = list(session.scalars(select(Person).where(Person.company_id == company_id).limit(200)))

    candidates: list[tuple[frozenset[str], tuple[int, int, int, int], Person]] = []
    for person in found:
        email_addr = _person_email(session, company_id, person.id)
        rank = _contact_match_rank(words, person, email_addr)
        if rank is not None:
            core_set = frozenset(_contact_name_parts(person.display_name)[0])
            candidates.append((core_set, rank, person))
    if not candidates:
        return []

    # Drop partial names subsumed by a longer matched contact name (e.g. `Jan` inside `Jan de Vries`).
    core_sets = [c for c, _, _ in candidates]
    non_subsumed = [item for item in candidates if not any(item[0] < other for other in core_sets)]

    # Within each name family (e.g. `Kanak Chougule_Seedicon` vs `Kanak Chougule (via Notes)`), keep best score.
    by_family: dict[frozenset[str], list[tuple[tuple[int, int, int, int], Person]]] = {}
    for core_set, rank, person in non_subsumed:
        by_family.setdefault(core_set, []).append((rank, person))

    winners: list[Person] = []
    for group in by_family.values():
        best_rank = max(r for r, _ in group)
        top_people = [p for r, p in group if r == best_rank]
        if allow_other:
            winners.extend(top_people)
        else:
            classified = [p for p in top_people if p.kind != PersonKind.other]
            if len(classified) == len(top_people) or (classified and best_rank[1] == 0 and best_rank[2] == 0):
                winners.extend(classified)
    return winners


def _named_contact(session: Session, company_id: UUID, words: str, *, allow_other: bool = False) -> Person | None:
    """The one saved contact the owner's own words name; None when nobody or several. Never the planner's case, and
    never an `other` person unless `allow_other` is set (for an actionable clarification)."""
    winners = _ranked_contacts(session, company_id, words, allow_other=allow_other)
    if len(winners) != 1:
        return None
    return winners[0]


def _ask(step: PlanStep, question: str, **data: Any) -> StepResult:
    return StepResult(step.intent, True, question, {"needs_recipient": True, **data}, None)


_COMPOSE_FILLER = frozenset(
    {
        "draft",
        "write",
        "compose",
        "send",
        "create",
        "make",
        "tell",
        "ask",
        "say",
        "saying",
        "inform",
        "let",
        "know",
        "new",
        "an",
        "a",
        "the",
        "email",
        "mail",
        "e-mail",
        "message",
        "bericht",
        "schrijf",
        "maak",
        "stuur",
        "een",
        "nieuwe",
        "voor",
        "aan",
        "to",
        "for",
        "him",
        "her",
        "them",
        "me",
        "about",
        "regarding",
        "re",
        "over",
        "met",
        "please",
        "pls",
        "astra",
        "at",
        "cc",
        "bcc",
        "hmm",
        "hm",
        "um",
        "uh",
        "erm",
        "oh",
        "ah",
        "ok",
        "okay",
        "maybe",
        "perhaps",
        "probably",
        "hey",
        "hi",
        "hello",
        "i",
        "i'm",
        "we",
        "you",
        "want",
        "need",
        "would",
        "like",
        "could",
        "can",
        "will",
        "just",
        "start",
        "begin",
        "open",
        "thread",
        "conversation",
        "fresh",
        "separate",
        "another",
    }
)
_HESITATION_PHRASE_RE = re.compile(r"\b(?:hmm+|hm+|uh+|um+|erm+|may\s+be)\b", re.IGNORECASE)
_COMPOSE_RECIPIENT_COMMA_RE = re.compile(
    r"^[^.\n]*?\b(?:send|write|draft|compose|email|e-mail|mail|stuur|schrijf|maak)\b"
    r"(?:\s+(?:an?|new|fresh|separate|another|the|een|nieuwe))*\s*(?:email|e-mail|mail|message|bericht)?"
    r"\s+(?:to|for|aan|voor)\s+[^,.\n]{1,60}?,\s*(?=.+)",
    re.IGNORECASE,
)
_LEADING_TOPIC_STOP_WORDS = frozenset(
    {"a", "an", "the", "for", "from", "in", "on", "of", "to", "at", "with", "and", "by", "about", "regarding"}
)
_LOWERCASE_SUBJ_WORDS = frozenset({"a", "an", "and", "at", "for", "from", "in", "of", "on", "or", "the", "to", "with"})
_EMAIL_TOKEN_RE = re.compile(r"\S+@\S+")
_VALID_EMAIL_RE = re.compile(r"^[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;]+$")
_COPY_SEGMENT_RE = re.compile(
    r"\b(?P<kind>bcc|cc)\b\s*[:=]?\s*(?P<addrs>(?:[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;]+(?:\s*(?:,|and|&)\s*)?)+)",
    re.IGNORECASE,
)
_ADD_COPY_EMAIL_RE = re.compile(
    r"(?:(?:also\s+)?(?:add|put|include|set|met|zet)\s+)"
    r"(?P<addrs>(?:[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;]+(?:\s*(?:,|and|en|&)\s*)?)+)"
    r"\s+(?:as|in|on|als)\s+(?P<kind>bcc|cc)\b",
    re.IGNORECASE,
)
_NAME_COPY_SEGMENT_RE = re.compile(
    r"\b(?P<kind>bcc|cc)\b\s*[:=]?\s*(?P<names>[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’\-.\s]{0,60}?)"
    r"(?=\s+(?:and\s+(?:bcc|cc)\b|about|regarding|over|met|with|saying|to|for|please|pls)\b|[,.;:!?\n]|$)",
    re.IGNORECASE,
)
_ADD_COPY_NAME_RE = re.compile(
    r"(?:(?:also\s+)?(?:add|put|include|set|met|zet)\s+)"
    r"(?P<names>[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’\-.\s]{0,60}?)"
    r"\s+(?:as|in|on|als)\s+(?P<kind>bcc|cc)\b",
    re.IGNORECASE,
)
_SKIP_COPY_RE = re.compile(
    r"\b(?:without\s+(?:cc|bcc|copy|copying)|no\s+(?:cc|bcc)|skip\s+(?:cc|bcc)|zonder\s+(?:cc|bcc))\b",
    re.IGNORECASE,
)
_SEPARATE_MAIL_RE = re.compile(
    r"\b(?:separate(?:ly)?|individual(?:ly)?|one\s+each|each\s+(?:one|person|recipient)|apart|afzonderlijk|elk\s+apart)\b",
    re.IGNORECASE,
)
_GROUP_MAIL_RE = re.compile(
    r"\b(?:one\s+(?:email|mail)|same\s+(?:email|mail)|group\s+(?:email|mail)|together|with\s+cc|in\s+cc|samen)\b",
    re.IGNORECASE,
)
MAX_MULTI_COMPOSE = 6


def _owner_copy_instructions(words: str) -> tuple[list[str], list[str], str]:
    """The Cc/Bcc addresses the owner typed, and his words without them: a recipient never comes from the model."""
    from email.utils import parseaddr

    cc_seen: dict[str, str] = {}
    bcc_seen: dict[str, str] = {}
    raw_text = words or ""
    for pattern in (_ADD_COPY_EMAIL_RE, _COPY_SEGMENT_RE):
        for m in pattern.finditer(raw_text):
            bucket = bcc_seen if m.group("kind").lower() == "bcc" else cc_seen
            for raw in _EMAIL_TOKEN_RE.findall(m.group("addrs")):
                _, addr = parseaddr(raw.strip(".,;:!?()[]<>"))
                addr = addr.strip()
                if _VALID_EMAIL_RE.fullmatch(addr):
                    bucket.setdefault(addr.lower(), addr)
        raw_text = pattern.sub(" ", raw_text)
    return list(cc_seen.values()), list(bcc_seen.values()), raw_text


def _person_email(session: Session, company_id: UUID, person_id: UUID) -> str | None:
    return session.scalar(
        select(ChannelIdentity.identity)
        .where(
            ChannelIdentity.company_id == company_id,
            ChannelIdentity.person_id == person_id,
            ChannelIdentity.channel == Channel.gmail,
            ChannelIdentity.valid_to.is_(None),
        )
        .order_by(ChannelIdentity.created_at.desc(), ChannelIdentity.id.desc())
        .limit(1)
    )


def _resolve_copy_details(
    session: Session,
    company_id: UUID,
    words: str,
    *,
    only_known_emails: bool = False,
) -> tuple[list[str], list[str], str, str | None, list[str]]:
    """Extract Cc/Bcc emails + saved contact names and flag any ambiguous/unmatched CC/BCC request to ask first."""
    cc_addrs, bcc_addrs, stripped = _owner_copy_instructions(words)
    has_directory = inspect(session.get_bind()).has_table("channel_identities")
    if only_known_emails and (cc_addrs or bcc_addrs):
        if has_directory:
            known = {
                row.lower()
                for row in session.scalars(
                    select(ChannelIdentity.identity).where(
                        ChannelIdentity.company_id == company_id,
                        ChannelIdentity.channel == Channel.gmail,
                        ChannelIdentity.valid_to.is_(None),
                    )
                )
                if row
            }
            cc_addrs = [a for a in cc_addrs if a.lower() in known]
            bcc_addrs = [a for a in bcc_addrs if a.lower() in known]
        else:
            cc_addrs = []
            bcc_addrs = []
    cc_seen = {a.lower(): a for a in cc_addrs}
    bcc_seen = {a.lower(): a for a in bcc_addrs}

    if not has_directory:
        return list(cc_seen.values()), list(bcc_seen.values()), stripped, None, []

    copy_issue: str | None = None
    copy_options: list[str] = []

    def _consume_name_copy(m: re.Match[str], *, explicit_verb: bool) -> str:
        nonlocal copy_issue, copy_options
        kind = m.group("kind").lower()
        kind_upper = kind.upper()
        raw_names = m.group("names").strip()
        bucket = bcc_seen if kind == "bcc" else cc_seen
        resolved_any = False
        for chunk in re.split(r"\s*(?:,|&|\band\b|\ben\b)\s*", raw_names):
            chunk = chunk.strip()
            if not chunk or "@" in chunk or chunk.casefold() in _COMPOSE_FILLER:
                continue
            matches = [p for p in people_matching(session, company_id, chunk) if p.kind != PersonKind.other]
            if not matches:
                if copy_issue is None and (explicit_verb or any(w[:1].isupper() for w in chunk.split())):
                    clean_chunk = shown_name(chunk)
                    copy_issue = (
                        f"I couldn't find an email address for “{clean_chunk}” to put in {kind_upper}. "
                        f"Please share their email address, or confirm drafting without {kind_upper}."
                    )
                    copy_options = [f"Draft without {kind_upper}"]
                continue
            if len(matches) > 1:
                if copy_issue is None:
                    names = ", ".join(shown_name(p.display_name) for p in matches[:3])
                    copy_issue = (
                        f"Multiple contacts matched “{shown_name(chunk)}” for {kind_upper}: {names}. "
                        "Which one should I copy?"
                    )
                    copy_options = [shown_name(p.display_name) for p in matches[:3]]
                continue
            addr = _person_email(session, company_id, matches[0].id)
            if addr:
                bucket.setdefault(addr.lower(), addr)
                resolved_any = True
            elif copy_issue is None:
                cname = shown_name(matches[0].display_name)
                copy_issue = (
                    f"I found {cname} in your contacts, but there's no email on file for {kind_upper}. "
                    f"Please share their email address, or confirm drafting without {kind_upper}."
                )
                copy_options = [f"Draft without {kind_upper}"]
        return " " if resolved_any else m.group(0)

    stripped = _ADD_COPY_NAME_RE.sub(lambda m: _consume_name_copy(m, explicit_verb=True), stripped)
    stripped = _NAME_COPY_SEGMENT_RE.sub(lambda m: _consume_name_copy(m, explicit_verb=False), stripped)
    return list(cc_seen.values()), list(bcc_seen.values()), stripped, copy_issue, copy_options


def _resolve_copy_hints(
    session: Session,
    company_id: UUID,
    words: str,
    *,
    only_known_emails: bool = False,
) -> tuple[list[str], list[str], str]:
    """Extract Cc/Bcc email addresses AND unambiguous saved contact names from Cc/Bcc clauses."""
    cc_addrs, bcc_addrs, stripped, _, _ = _resolve_copy_details(
        session, company_id, words, only_known_emails=only_known_emails
    )
    return cc_addrs, bcc_addrs, stripped


def _apply_copy_hints(
    engine: Engine,
    company_id: UUID,
    approval_ids: Sequence[UUID | str],
    cc_addrs: Sequence[str],
    bcc_addrs: Sequence[str],
) -> None:
    """Attach owner-requested suggested_cc/suggested_bcc to pending ActionRow payloads."""
    if not (cc_addrs or bcc_addrs) or not approval_ids:
        return
    uuids: list[UUID] = []
    for raw in approval_ids:
        try:
            uuids.append(raw if isinstance(raw, UUID) else UUID(str(raw)))
        except (ValueError, TypeError):
            continue
    if not uuids or not inspect(engine).has_table("actions"):
        return
    with Session(engine) as session, session.begin():
        rows = session.scalars(
            select(ActionRow)
            .join(Approval, Approval.action_id == ActionRow.id)
            .where(
                Approval.company_id == company_id,
                Approval.id.in_(uuids),
                ActionRow.company_id == company_id,
                ActionRow.type == ActionType.reply_draft,
            )
        ).all()
        for act in rows:
            payload = dict(act.payload or {})
            if cc_addrs:
                payload["suggested_cc"] = list(cc_addrs)
            if bcc_addrs:
                payload["suggested_bcc"] = list(bcc_addrs)
            act.payload = payload


def _extract_owner_emails(words: str) -> list[str]:
    """Return ordered deduplicated valid emails explicitly typed in the owner's own words."""
    from email.utils import parseaddr

    found: list[str] = []
    seen: set[str] = set()
    for raw in _EMAIL_TOKEN_RE.findall(words or ""):
        _, addr = parseaddr(raw.strip(".,;:!?()[]<>"))
        addr = addr.strip()
        if _VALID_EMAIL_RE.fullmatch(addr) and addr.lower() not in seen:
            seen.add(addr.lower())
            found.append(addr)
    return found


def _extract_owner_email(words: str) -> str | None:
    """Return a single valid email explicitly typed in the owner's own question, or None."""
    found = _extract_owner_emails(words)
    return found[0] if len(found) == 1 else None


def _extract_compose_topic(words: str, person_name: str, strip_addrs: Sequence[str] = ()) -> str:
    cleaned = _HESITATION_PHRASE_RE.sub("", _EMAIL_TOKEN_RE.sub("", words))
    cleaned = _COMPOSE_RECIPIENT_COMMA_RE.sub("", cleaned, count=1)
    core_parts, qual_parts = _contact_name_parts(person_name)
    name_parts = set(core_parts) | set(qual_parts)
    for addr in strip_addrs:
        name_parts.update(_email_hint_tokens(addr))
    kept: list[str] = []
    skip_next_org = False
    for tok in re.findall(r"[^\s,.;:!?]+", cleaned):
        tok_low = tok.casefold()
        if skip_next_org:
            skip_next_org = False
            if tok_low not in _LEADING_TOPIC_STOP_WORDS:
                continue
        if _token_in_words(tok_low, list(name_parts)) or tok_low in _COMPOSE_FILLER:
            continue
        if tok_low == "from" and not kept:
            skip_next_org = True
            continue
        kept.append(tok)
    while kept and kept[0].casefold() in _LEADING_TOPIC_STOP_WORDS:
        kept.pop(0)
    while kept and kept[-1].casefold() in _LEADING_TOPIC_STOP_WORDS:
        kept.pop()
    return " ".join(kept).strip()


_BRAND_SUBJECT_WORDS = {
    "whatsapp": "WhatsApp",
    "gmail": "Gmail",
    "brixx": "BRIXX",
    "vve": "VvE",
    "iban": "IBAN",
}


def _format_compose_subject(subject_topic: str, recipient_name: str) -> str:
    raw = " ".join(_HESITATION_PHRASE_RE.sub("", subject_topic or "").split()).strip()
    words: list[str] = []
    total = 0
    for tok in raw.split():
        added = len(tok) + (1 if words else 0)
        if words and total + added > 60:
            break
        words.append(tok)
        total += added
    while words and words[0].lower() in _LOWERCASE_SUBJ_WORDS:
        words.pop(0)
    while words and words[-1].lower() in _LOWERCASE_SUBJ_WORDS:
        words.pop()
    if not words:
        return f"HR Real Estate — {recipient_name}"
    formatted: list[str] = []
    for idx, word in enumerate(words):
        if branded := _BRAND_SUBJECT_WORDS.get(word.lower()):
            formatted.append(branded)
        elif word.isupper() and len(word) >= 2:
            formatted.append(word)
        elif idx > 0 and word.lower() in _LOWERCASE_SUBJ_WORDS:
            formatted.append(word.lower())
        elif word[0].islower():
            formatted.append(word[0].upper() + word[1:])
        else:
            formatted.append(word)
    return f"HR Real Estate — {' '.join(formatted)}"


def _open_person_cases(session: Session, company_id: UUID, person_id: UUID, limit: int = 5) -> list[tuple[UUID, str]]:
    cases = session.scalars(
        select(Case)
        .where(
            Case.company_id == company_id,
            Case.primary_person_id == person_id,
            Case.state.in_(case_repo.OPEN_STATES),
        )
        .order_by(Case.opened_at.desc(), Case.id.desc())
        .limit(limit * 2)
    ).all()
    if not cases:
        return []
    out: list[tuple[UUID, str]] = []
    for case in cases:
        has_in = session.scalar(
            select(MessageRow.id)
            .join(CaseLink, CaseLink.message_id == MessageRow.id)
            .where(
                CaseLink.company_id == company_id,
                CaseLink.case_id == case.id,
                MessageRow.direction == Direction.inbound,
            )
            .limit(1)
        )
        if has_in is not None:
            out.append((case.id, (case.summary or "active thread")[:80]))
            if len(out) >= limit:
                break
    return out


def _person_compose_context(session: Session, company_id: UUID, person_id: UUID) -> tuple[str, list[Source]]:
    parts: list[str] = []
    sources: list[Source] = []
    unit = session.scalar(
        select(Unit)
        .join(Case, Case.unit_id == Unit.id)
        .where(Case.company_id == company_id, Case.primary_person_id == person_id)
        .order_by(Case.opened_at.desc())
        .limit(1)
    )
    if unit is not None:
        parts.append(f"Property: {unit.address or unit.label}")
    msgs = session.execute(
        select(MessageRow.id, MessageRow.sent_at, MessageRow.text)
        .where(MessageRow.company_id == company_id, MessageRow.person_id == person_id)
        .order_by(MessageRow.sent_at.desc())
        .limit(3)
    ).all()
    for mid, sent_at, text in msgs:
        snippet = sanitize(" ".join((text or "").split()))[:160]
        if snippet:
            date_str = sent_at.date().isoformat()
            parts.append(f"Prior mail ({date_str}): {snippet}")
            sources.append(Source(kind="message", ref=str(mid), label=f"Mail ({date_str})"))
    docs = session.execute(
        select(DocumentRow.id, DocumentRow.title, DocumentRow.doc_type)
        .join(DocumentLink, DocumentLink.document_id == DocumentRow.id)
        .where(
            DocumentLink.company_id == company_id,
            DocumentLink.kind == DocLinkKind.person,
            DocumentLink.ref_id == person_id,
        )
        .limit(3)
    ).all()
    for did, title, doc_type in docs:
        clean_title = sanitize(title)[:80]
        parts.append(f"Document ({doc_type}): {clean_title}")
        sources.append(Source(kind="document", ref=str(did), label=clean_title or f"Document ({doc_type})"))
    return "\n".join(parts), sources


def _compose_draft_frame(fallback: Sequence[str]) -> str:
    """Greeting + empty body + sign-off frame so the model composes fresh prose instead of echoing instructions."""
    if not fallback:
        return ""
    parts = [part.strip() for part in fallback[0].split("\n\n") if part.strip()]
    if len(parts) >= 3:
        return f"{parts[0]}\n\n\n\n" + "\n\n".join(parts[2:])
    return fallback[0]


def _ai_compose_variants(
    ctx: Ctx, person_name: str, topic: str, dossier: str, fallback: list[str]
) -> tuple[list[str], bool]:
    """(variants, whether the lookup's text reached the writer): the template fallback never carries it."""
    if ctx.settings.llm_model == "fake":
        return fallback, False
    lang_name = "Dutch" if fallback and fallback[0].startswith("Beste ") else "English"
    instruction = (
        f"Compose a concise, direct {lang_name} email from Harjot Singh to {person_name} "
        f"fulfilling the owner's request: {topic}"
    )
    if dossier:
        instruction += f"\nUse relevant verified context only:\n{dossier}"
    prompt = enhance_style_prompt(instruction, _compose_draft_frame(fallback), channel="gmail", lookup=ctx.handover)
    spec = ENHANCE_STYLE_LOOKUP if ctx.handover else ENHANCE_STYLE
    try:
        out = run_agent(ctx.engine, ctx.settings, spec, prompt, CallContext(ctx.company_id, "compose_mail")).output
        cleaned = [v.strip() for v in out.variants if v and v.strip()][:2]
        return (cleaned, bool(ctx.handover)) if cleaned else (fallback, False)
    except Exception:
        return fallback, False


def _owner_turns(ctx: Ctx) -> list[str]:
    """Earlier owner-authored messages from `ctx.history` (newest first, max 4); never model output. The dashboard
    sends the message being answered as the last line too: it is not an earlier turn."""
    current = " ".join((ctx.question or "").split())
    turns: list[str] = []
    for line in reversed(ctx.history or ()):
        if line.lower().startswith("owner:"):
            text = line.partition(":")[2].strip()
            if text and " ".join(text.split()) != current:
                turns.append(text)
            if len(turns) >= 4:
                break
    return turns


def _recent_agent_summaries(ctx: Ctx, limit: int = 4) -> list[str]:
    """Astra answers from at most the last `limit` (4) chat turns in `ctx.history` (newest first)."""
    summaries: list[str] = []
    owner_seen = 0
    total_chars = 0
    for line in reversed(ctx.history or ()):
        low = line.lower()
        if low.startswith("owner:"):
            owner_seen += 1
            if owner_seen > limit:
                break
        elif low.startswith(("agent:", "assistant:")):
            text = sanitize(" ".join(line.partition(":")[2].split()))
            if text:
                clipped = text[:500]
                if total_chars + len(clipped) > 1200:
                    break
                summaries.append(clipped)
                total_chars += len(clipped)
    return summaries


def _has_content(ctx: Ctx, topic: str, used_chat_summary: bool) -> bool:
    """The owner said what the mail should say (the planner's reading), here, earlier or as "that summary"."""
    said = choices(ctx).draft_change or choices(ctx).content_earlier
    return used_chat_summary or bool(ctx.handover) or (said and bool(topic))


FROM_CHAT_NOTE = "This draft includes text from this chat. Check it before sending."
FROM_EARLIER_NOTE = "This draft uses what you wrote earlier in this chat. Check it is about the right person."
FROM_LOOKUP_NOTE = "This draft was written with what the lookup before it found. Check it before sending."
FIXED_NOTES = (FROM_CHAT_NOTE, FROM_EARLIER_NOTE, FROM_LOOKUP_NOTE)


def draft_notes(*, chat: bool, earlier: bool, lookup: bool) -> list[str]:
    """What the owner must know before sending a draft that reused text: stored on the action so every place that
    shows the draft (the chat answer, the Inbox card) can say it."""
    return [note for note, used in zip(FIXED_NOTES, (chat, earlier, lookup), strict=True) if used]


def _format_open_cases_prompt(person_name: str, open_cases: Sequence[tuple[UUID, str]]) -> str:
    open_cases = [(case_id, shown_name(summary)) for case_id, summary in open_cases]
    person_name = shown_name(person_name)
    if len(open_cases) == 1:
        return (
            f"I see {person_name} already has an open thread ({open_cases[0][1]}). "
            "Would you like to reply there, or start a fresh email — and what should it say?"
        )
    lines = "\n".join(f"{idx}. {summary}" for idx, (_, summary) in enumerate(open_cases, 1))
    return (
        f"{person_name} currently has {len(open_cases)} open threads:\n{lines}\n"
        "Which thread should I reply to, or would you prefer to start a new email (and what should it cover)?"
    )


def _strip_known_emails(text: str, addrs: Sequence[str]) -> str:
    """Remove resolved recipient email tokens before `guidance_for` so target addresses do not become `[redacted]`."""
    drop = {a.strip().lower() for a in addrs if a and a.strip()}
    if not drop or not text:
        return text
    cleaned = _EMAIL_TOKEN_RE.sub(
        lambda m: "" if m.group(0).strip(".,;:!?()[]<>").lower() in drop else m.group(0),
        text,
    )
    return " ".join(cleaned.split()).strip()


def _resolve_compose_topic_with_source(
    session: Session,
    ctx: Ctx,
    words_no_copies: str,
    prev_turns: Sequence[str],
    person_name: str,
    guidance: Guidance,
    agent_summaries: Sequence[str],
    *,
    force_prev: bool = False,
    strip_addrs: Sequence[str] = (),
) -> tuple[str, Guidance, bool, bool]:
    topic = _extract_compose_topic(words_no_copies, person_name, strip_addrs)
    used_chat_summary = bool(agent_summaries) and choices(ctx).uses_chat
    if used_chat_summary:
        return "Summary", guidance, used_chat_summary, False
    is_choice_reply = bool(
        _GROUP_MAIL_RE.search(words_no_copies)
        or _SEPARATE_MAIL_RE.search(words_no_copies)
        or _SKIP_COPY_RE.search(words_no_copies)
    )
    wants_prev = (
        (choices(ctx).content_earlier and not choices(ctx).draft_change)
        or (force_prev and (not topic or is_choice_reply))
        or (not topic and bool(prev_turns))
    )
    if wants_prev:  # look up what the owner wrote in an earlier turn (e.g. Turn 1 topic + Turn 2 external email)
        for prev in prev_turns[:2] if (not force_prev and not choices(ctx).content_earlier) else prev_turns:
            _, _, prev_no_copies = _resolve_copy_hints(session, ctx.company_id, prev)
            if candidate := _extract_compose_topic(prev_no_copies, person_name, strip_addrs):
                prev_guidance = guidance_for(_strip_known_emails(prev, strip_addrs))
                return candidate, prev_guidance, used_chat_summary, True
        if choices(ctx).content_earlier and not choices(ctx).draft_change:
            return "", guidance, used_chat_summary, False
    return topic, guidance, used_chat_summary, False


def _resolve_compose_topic(
    session: Session,
    ctx: Ctx,
    words_no_copies: str,
    prev_turns: Sequence[str],
    person_name: str,
    guidance: Guidance,
    agent_summaries: Sequence[str],
    *,
    force_prev: bool = False,
) -> tuple[str, Guidance, bool]:
    topic, resolved_guidance, used_chat_summary, _ = _resolve_compose_topic_with_source(
        session,
        ctx,
        words_no_copies,
        prev_turns,
        person_name,
        guidance,
        agent_summaries,
        force_prev=force_prev,
    )
    return topic, resolved_guidance, used_chat_summary


def _recipient(session: Session, company_id: UUID, words: str, picked: str | None) -> Person | None:
    """The contact the mail goes to. A request that also names who it is about holds two names: the plan says which is
    the recipient, and only a contact whose full name the owner wrote can be it."""
    if picked:
        picked_matches = [
            p
            for p in _ranked_contacts(session, company_id, picked, allow_other=True)
            if _contact_match_rank(words, p) is not None
        ]
        if len(picked_matches) == 1:
            return picked_matches[0]
    return _named_contact(session, company_id, words)


def _named_contacts_all(session: Session, company_id: UUID, words: str, picked: str | None) -> list[Person]:
    """All saved non-`other` contacts explicitly named in `words` (plus `picked` if matched cleanly)."""
    full = _ranked_contacts(session, company_id, words, picked=picked, allow_other=False)
    if full:
        return full
    single = _recipient(session, company_id, words, picked)
    return [single] if single is not None else []


def _collect_compose_targets(
    session: Session,
    company_id: UUID,
    words_no_copies: str,
    picked: str | None,
) -> tuple[list[tuple[Person | None, str | None]], Person | None]:
    """Return ordered `(person, typed_email)` targets plus the first person lacking an email on file (if any)."""
    people = _named_contacts_all(session, company_id, words_no_copies, picked)
    typed_emails = _extract_owner_emails(words_no_copies)
    targets: list[tuple[Person | None, str | None]] = []
    seen_addrs: set[str] = set()
    missing_email_person: Person | None = None
    for p in people:
        addr = _person_email(session, company_id, p.id)
        if not addr:
            if missing_email_person is None:
                missing_email_person = p
            continue
        if addr.lower() not in seen_addrs:
            seen_addrs.add(addr.lower())
            targets.append((p, None))
    allow_typed = not targets or missing_email_person is not None or len(typed_emails) >= 2
    for addr in typed_emails if allow_typed else ():
        if addr.lower() not in seen_addrs:
            seen_addrs.add(addr.lower())
            targets.append((None, addr))
    return targets, missing_email_person


def _create_compose_action(
    session: Session,
    ctx: Ctx,
    *,
    recipient_name: str,
    case_id: UUID,
    compose_to: str | None,
    suggested_to: str | None,
    cc_addrs: Sequence[str],
    bcc_addrs: Sequence[str],
    topic: str,
    guidance: Guidance,
    used_chat_summary: bool,
    agent_summaries: Sequence[str],
    dossier: str,
    includes_chat: bool,
) -> tuple[UUID, list[str], str, str, bool]:
    first_name = (recipient_name or "there").split()[0]
    subject_topic = ctx.handover_topic if ctx.handover_topic and not choices(ctx).draft_change else topic
    subject = _format_compose_subject(subject_topic, recipient_name)
    note = agent_summaries[0][:350] if used_chat_summary and agent_summaries else (guidance.text or topic)[:350]
    owner_request = (guidance.text or topic).strip()
    asked = (
        f"{owner_request}. Include this chat summary: {agent_summaries[0][:350]}"
        if includes_chat and agent_summaries
        else owner_request
    )
    lang = detect_language(asked or ctx.question)
    if lang == "nl":
        fallback = [
            f"Beste {first_name},\n\n{note}\n\nGroet,\n\nHarjot Singh",
            f"Hi {first_name},\n\n{note}\n\nBest regards,\n\nHarjot Singh",
        ]
    else:
        fallback = [
            f"Hi {first_name},\n\n{note}\n\nBest regards,\n\nHarjot Singh",
            f"Beste {first_name},\n\n{note}\n\nGroet,\n\nHarjot Singh",
        ]
    variants, used_lookup = _ai_compose_variants(ctx, recipient_name, asked, dossier, fallback)
    payload = ReplyDraftPayload(
        kind="reply_draft",
        channel=Channel.gmail,
        subject=subject,
        body_variants=variants,
        commitments=[],
    )
    action_payload: dict[str, Any] = {
        **payload.model_dump(mode="json"),
        "compose": True,
        "compose_to": compose_to,
    }
    if notes := draft_notes(chat=includes_chat, earlier=choices(ctx).content_earlier, lookup=used_lookup):
        action_payload["draft_notes"] = notes
    if suggested_to is not None:
        action_payload["suggested_to"] = suggested_to
    primary_lower = (compose_to or suggested_to or "").strip().lower()
    clean_cc = [a for a in cc_addrs if a.lower() != primary_lower]
    clean_bcc = [a for a in bcc_addrs if a.lower() != primary_lower]
    if clean_cc:
        action_payload["suggested_cc"] = clean_cc
    if clean_bcc:
        action_payload["suggested_bcc"] = clean_bcc
    action = ActionRow(
        company_id=ctx.company_id,
        case_id=case_id,
        type=ActionType.reply_draft,
        status=ActionStatus.pending_approval,
        payload=action_payload,
        rationale="Owner-initiated compose mail via Super Agent.",
        draft_version=1,
        prompt_version="compose/v1",
        context_ref=[],
    )
    session.add(action)
    session.flush()
    case_row = session.get(Case, case_id) if hasattr(session, "get") else None
    if case_row is not None and not (case_row.summary or "").strip():
        target_label = shown_name(suggested_to or compose_to or recipient_name)
        subj_clean = subject.removeprefix("HR Real Estate — ").strip()
        case_row.summary = f"Outbound draft to {target_label}: {subj_clean}"[:200]
    approval_id = approvals.open_approval(
        session, ctx.company_id, action.id, 1, urgency=Urgency.normal, now=datetime.now(UTC)
    )
    return approval_id, variants, subject, note, used_lookup


def compose_mail(ctx: Ctx, step: PlanStep) -> StepResult:
    """Draft brand-new outbound email(s) to saved contacts and/or owner-typed emails, asking first if unclear."""
    words, _, skip_copy = _merge_cc_followup(ctx, step)
    if not words:
        return failed(step, NEED_DETAIL)
    prev_turns = _owner_turns(ctx)
    agent_summaries = _recent_agent_summaries(ctx, limit=4)
    guidance = guidance_for(words)

    with Session(ctx.engine) as session, session.begin():
        cc_addrs, bcc_addrs, words_no_copies, copy_issue, copy_opts = _resolve_copy_details(
            session, ctx.company_id, words
        )
        if copy_issue and not skip_copy:
            copy_kind = "bcc" if "BCC" in copy_issue else "cc"
            return _ask(
                step,
                copy_issue,
                clarify_options=copy_opts,
                followup={
                    "intent": Intent.compose_mail.value,
                    "reason": "cc_disambig",
                    "copy_kind": copy_kind,
                    "original_query": words,
                    "person": step.person,
                    "options": copy_opts,
                },
            )

        targets, missing_email_person = _collect_compose_targets(session, ctx.company_id, words_no_copies, step.person)
        from_prev_turn = False
        if not targets and missing_email_person is None:
            for prev in prev_turns:
                p_cc, p_bcc, prev_no_copies, _, _ = _resolve_copy_details(session, ctx.company_id, prev)
                if not skip_copy:
                    if not cc_addrs and p_cc:
                        cc_addrs = p_cc
                    if not bcc_addrs and p_bcc:
                        bcc_addrs = p_bcc
                targets, missing_email_person = _collect_compose_targets(session, ctx.company_id, prev_no_copies, None)
                if targets or missing_email_person is not None:
                    from_prev_turn = True
                    break

        if not targets and missing_email_person is not None:
            missing = (
                f"I found {missing_email_person.display_name} in your contacts, "
                "but there is no email address on file for them."
            )
            return _ask(
                step, f"{missing} Add it to their contact, then ask again.", person_id=str(missing_email_person.id)
            )

        if not targets:
            unclassified = _named_contact(session, ctx.company_id, words_no_copies, allow_other=True)
            if unclassified is None:
                for prev in prev_turns:
                    unclassified = _named_contact(session, ctx.company_id, prev, allow_other=True)
                    if unclassified is not None:
                        break
            if unclassified is not None:
                email_hint = _person_email(session, ctx.company_id, unclassified.id)
                addr_note = f" ({email_hint})" if email_hint else ""
                return _ask(
                    step,
                    f"I found {shown_name(unclassified.display_name)}{addr_note} as an unclassified sender. "
                    "Classify them in Contacts first, or type their email address directly so I can draft it.",
                )
            return _ask(step, "Who should I send this email to? Just share their name or email address.")

        if len(targets) > MAX_MULTI_COMPOSE:
            return _ask(
                step,
                f"You listed {len(targets)} recipients — I can draft up to {MAX_MULTI_COMPOSE} "
                "separate emails at once. Which recipients should I draft first?",
            )

        wants_separate = _SEPARATE_MAIL_RE.search(words) is not None
        wants_group = _GROUP_MAIL_RE.search(words) is not None
        if len(targets) >= 2 and not wants_separate and not wants_group:
            labels = [shown_name(p.display_name) if p is not None else str(addr) for p, addr in targets[:4]]
            listed = ", ".join(labels)
            return _ask(
                step,
                f"You listed {len(targets)} recipients ({listed}). "
                "Should I create **separate drafts for each person**, or **one email** with the others in CC?",
                clarify_options=["Separate drafts for each", "One email with CC"],
            )

        if len(targets) >= 2 and wants_group:
            extra_cc = [
                _person_email(session, ctx.company_id, p.id) if p is not None else addr for p, addr in targets[1:]
            ]
            cc_addrs = list(dict.fromkeys([*cc_addrs, *(a for a in extra_cc if a)]))
            targets = [targets[0]]

        resolved_addrs = [*(addr for _, addr in targets if addr), *cc_addrs, *bcc_addrs]
        if resolved_addrs:
            guidance = guidance_for(_strip_known_emails(words, resolved_addrs))

        context_sources: list[Source] = []
        used_chat_summary = False
        includes_chat = False

        if len(targets) == 1:
            person, typed_email = targets[0]
            person_name = person.display_name if person is not None else ""
            topic, guidance, used_chat_summary, topic_from_prev = _resolve_compose_topic_with_source(
                session,
                ctx,
                words_no_copies,
                prev_turns,
                person_name,
                guidance,
                agent_summaries,
                force_prev=from_prev_turn,
                strip_addrs=resolved_addrs,
            )
            has_compose_content = (
                _has_content(ctx, topic, used_chat_summary) or from_prev_turn or (topic_from_prev and bool(topic))
            )
            if person is not None:
                if not has_compose_content:
                    open_cases = _open_person_cases(session, ctx.company_id, person.id, limit=5)
                    if open_cases and not choices(ctx).new_mail:
                        extra: dict[str, Any] = {
                            "person_id": str(person.id),
                            "person_name": shown_name(person.display_name),
                            "case_id": str(open_cases[0][0]),
                            "open_cases": [{"case_id": str(cid), "summary": csum} for cid, csum in open_cases[:3]],
                        }
                        return _ask(step, _format_open_cases_prompt(person.display_name, open_cases), **extra)
                    ask_text = (
                        f"Happy to write a new email to {person.display_name} — "
                        "what details and subject should I include?"
                        if choices(ctx).new_mail
                        else f"I checked, and there's no open thread with {person.display_name} yet. "
                        "Tell me what you'd like the email to say and I'll draft it for you."
                    )
                    return _ask(step, ask_text, person_id=str(person.id))
                email_addr = _person_email(session, ctx.company_id, person.id)
                if not email_addr:
                    return _ask(
                        step,
                        f"I found {person.display_name} in your contacts, but there is no email address on file. "
                        "Add it to their contact, then ask again.",
                        person_id=str(person.id),
                    )
                dossier, context_sources = _person_compose_context(session, ctx.company_id, person.id)
                case_id = case_repo.create_case(
                    session, ctx.company_id, person.id, Category.administration, Urgency.normal
                )
                recipient_name = person.display_name
                compose_to: str | None = email_addr
                suggested_to: str | None = None
            elif typed_email is not None:
                if not has_compose_content:
                    return _ask(
                        step,
                        f"There's no open thread with {typed_email}. "
                        "What should the whole email say (main details and preferred subject)?",
                    )
                dossier = ""
                case_id = case_repo.create_case(session, ctx.company_id, None, Category.administration, Urgency.normal)
                recipient_name = typed_email.split("@", 1)[0]
                compose_to = None
                suggested_to = typed_email
            else:
                return _ask(step, "Who should I send this email to? Just share their name or email address.")

            includes_chat = bool(used_chat_summary and agent_summaries)
            if includes_chat:
                chat_block = "Recent chat summary (last 4 turns):\n" + "\n".join(f"- {s}" for s in agent_summaries)
                dossier = f"{chat_block}\n{dossier}".strip() if dossier else chat_block

            approval_id, variants, subject, note, used_lookup = _create_compose_action(
                session,
                ctx,
                recipient_name=recipient_name,
                case_id=case_id,
                compose_to=compose_to,
                suggested_to=suggested_to,
                cc_addrs=cc_addrs,
                bcc_addrs=bcc_addrs,
                topic=topic,
                guidance=guidance,
                used_chat_summary=used_chat_summary,
                agent_summaries=agent_summaries,
                dossier=dossier,
                includes_chat=includes_chat,
            )
            views = draft_views(variants, note)
            data: dict[str, Any] = {
                "includes_chat": includes_chat,
                "includes_lookup": used_lookup,
                "from_earlier": choices(ctx).content_earlier or topic_from_prev,
                "approval_ids": [str(approval_id)],
                "case_id": str(case_id),
                "draft_version": 1,
                "drafts": views,
                "details_removed": guidance.redacted,
                "superseded_approval_id": None,
            }
            linked = _linked_sources(ctx, context_sources)
            if linked:
                data["sources"] = linked
            summary = drafted_summary(
                f"New email draft to {shown_name(recipient_name)}, subject “{shown_name(subject)}”. "
                "Tell me if you want to add or change anything, or approve below to send.",
                views,
                details_removed=guidance.redacted,
            )
            return StepResult(step.intent, True, summary, data, "inbox")

        # Multiple separate recipients
        topic, guidance, used_chat_summary, _topic_from_prev = _resolve_compose_topic_with_source(
            session,
            ctx,
            words_no_copies,
            prev_turns,
            "",
            guidance,
            agent_summaries,
            force_prev=from_prev_turn,
            strip_addrs=resolved_addrs,
        )
        if not topic and not used_chat_summary and not ctx.handover:
            return _ask(
                step,
                "What should these separate emails say (main details and subject)?",
            )
        includes_chat = bool(used_chat_summary and agent_summaries)
        all_approval_ids: list[str] = []
        all_views: list[dict[str, Any]] = []
        created_names: list[str] = []
        any_lookup = False
        first_case_id: UUID | None = None
        for person, typed_email in targets:
            if person is not None:
                email_addr = _person_email(session, ctx.company_id, person.id)
                if not email_addr:
                    continue
                dossier, srcs = _person_compose_context(session, ctx.company_id, person.id)
                context_sources.extend(srcs)
                cid = case_repo.create_case(session, ctx.company_id, person.id, Category.administration, Urgency.normal)
                rec_name = person.display_name
                c_to: str | None = email_addr
                s_to: str | None = None
            elif typed_email is not None:
                dossier = ""
                cid = case_repo.create_case(session, ctx.company_id, None, Category.administration, Urgency.normal)
                rec_name = typed_email.split("@", 1)[0]
                c_to = None
                s_to = typed_email
            else:
                continue
            if first_case_id is None:
                first_case_id = cid
            if includes_chat:
                chat_block = "Recent chat summary (last 4 turns):\n" + "\n".join(f"- {s}" for s in agent_summaries)
                dossier = f"{chat_block}\n{dossier}".strip() if dossier else chat_block
            aid, variants, subject, note, used_lookup = _create_compose_action(
                session,
                ctx,
                recipient_name=rec_name,
                case_id=cid,
                compose_to=c_to,
                suggested_to=s_to,
                cc_addrs=cc_addrs,
                bcc_addrs=bcc_addrs,
                topic=topic,
                guidance=guidance,
                used_chat_summary=used_chat_summary,
                agent_summaries=agent_summaries,
                dossier=dossier,
                includes_chat=includes_chat,
            )
            any_lookup = any_lookup or used_lookup
            all_approval_ids.append(str(aid))
            all_views.extend(draft_views(variants, note)[:1])
            created_names.append(shown_name(rec_name))

    data = {
        "includes_chat": includes_chat,
        "includes_lookup": any_lookup,
        "from_earlier": choices(ctx).content_earlier or _topic_from_prev,
        "approval_ids": all_approval_ids,
        "case_id": str(first_case_id) if first_case_id else None,
        "draft_version": 1,
        "drafts": all_views,
        "details_removed": guidance.redacted,
        "superseded_approval_id": None,
    }
    linked = _linked_sources(ctx, context_sources)
    if linked:
        data["sources"] = linked
    summary = drafted_summary(
        f"Prepared {len(all_approval_ids)} separate email drafts for {', '.join(created_names)}. "
        "Review and tap **Accept and send** on each card below.",
        all_views,
        details_removed=guidance.redacted,
    )
    return StepResult(step.intent, True, summary, data, "inbox")
