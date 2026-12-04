"""Bulk reply drafting for Super Agent: DB-first filtering, bounded-parallel drafting, and top-3 card + thread links.

When Harjot asks to draft replies for multiple threads (e.g. "all mails from Wednesday without a draft" or
"this week's unanswered emails"), we:
1. Query open cases in Postgres filtered by the requested date window and skip any case that already has a
   pending draft (`redraft.message_state(...).kind == "pending"`), is already answered, or needs no reply.
2. Draft up to `MAX_BULK_DRAFTS` qualifying threads using bounded concurrency (`MAX_WORKERS = 3`), where
   each worker opens its own SQLAlchemy Session via `propose_for_message`.
3. Return at most `MAX_INLINE_CARDS` (3) `approval_ids` for inline preview cards in chat, plus `bulk_items`
   (case_id, label, first_line) and exact counts so the owner gets a complete summary and clickable thread links.
"""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.context.message_origin import is_owner_authored
from app.contracts import ActionType, Direction, Intent, PlanStep, Understanding
from app.core.logging import get_logger
from app.db.models import ActionRow, Approval, Case, CaseLink, MessageRow, UnderstandingRow
from app.pipeline import propose, redraft, understand
from app.pipeline.batch_outcome import (
    BatchCounts,
    BatchItem,
    CheckpointParse,
    build_batch_data,
    filter_candidate_dicts,
    parse_checkpoint_reply,
)
from app.pipeline.case_repo import OPEN_STATES
from app.pipeline.concierge_base import Ctx, StepResult
from app.pipeline.draft_scope import wants_draft

log = get_logger(__name__)

AMSTERDAM = ZoneInfo("Europe/Amsterdam")
CONFIRM_THRESHOLD = 5
MAX_BULK_DRAFTS = 12
MAX_INLINE_CARDS = 3
MAX_WORKERS = 3
FIRST_LINE_CHARS = 90
ESTIMATED_SEC_PER_BATCH = 8

_WEEKDAYS = {
    "monday": 0,
    "maandag": 0,
    "tuesday": 1,
    "dinsdag": 1,
    "wednesday": 2,
    "woensdag": 2,
    "thursday": 3,
    "donderdag": 3,
    "friday": 4,
    "vrijdag": 4,
    "saturday": 5,
    "zaterdag": 5,
    "sunday": 6,
    "zondag": 6,
}


@dataclass(frozen=True)
class BulkCandidate:
    case_id: UUID
    message_id: UUID
    label: str
    sent_at: datetime


@dataclass(frozen=True)
class BulkDraftedItem:
    case_id: UUID
    approval_id: UUID
    label: str
    first_line: str


def parse_date_window(text: str, now: datetime) -> tuple[datetime, datetime] | None:
    """Parse a relative date window ('today', 'yesterday', weekday name, 'this week', 'this month', 'this year')
    in Europe/Amsterdam and return (start_utc, end_utc), or None when no date filter is specified."""
    low = " ".join(text.casefold().split())
    local_now = now.astimezone(AMSTERDAM) if now.tzinfo else now.replace(tzinfo=UTC).astimezone(AMSTERDAM)
    today_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)

    def _to_utc(start_local: datetime, end_local: datetime) -> tuple[datetime, datetime]:
        return start_local.astimezone(UTC), end_local.astimezone(UTC)

    if re.search(r"\b(today|vandaag)\b", low):
        return _to_utc(today_start, today_start + timedelta(days=1))
    if re.search(r"\b(yesterday|gisteren)\b", low):
        return _to_utc(today_start - timedelta(days=1), today_start)
    for name, wd in _WEEKDAYS.items():
        if re.search(rf"\b{name}\b", low):
            days_back = (today_start.weekday() - wd) % 7
            day_start = today_start - timedelta(days=days_back)
            return _to_utc(day_start, day_start + timedelta(days=1))
    if re.search(r"\b(this week|deze week)\b", low):
        week_start = today_start - timedelta(days=today_start.weekday())
        return _to_utc(week_start, week_start + timedelta(days=7))
    if re.search(r"\b(last week|vorige week)\b", low):
        week_start = today_start - timedelta(days=today_start.weekday() + 7)
        return _to_utc(week_start, week_start + timedelta(days=7))
    if re.search(r"\b(this month|deze maand)\b", low):
        month_start = today_start.replace(day=1)
        next_month = (month_start + timedelta(days=32)).replace(day=1)
        return _to_utc(month_start, next_month)
    if re.search(r"\b(this year|dit jaar)\b", low):
        year_start = today_start.replace(month=1, day=1)
        return _to_utc(year_start, year_start.replace(year=year_start.year + 1))
    return None


def _first_line(text: str) -> str:
    for raw in text.splitlines():
        clean = " ".join(raw.split())
        if clean:
            if len(clean) <= FIRST_LINE_CHARS:
                return clean
            cut = clean[:FIRST_LINE_CHARS]
            sp = cut.rfind(" ")
            return (cut[:sp] if sp > FIRST_LINE_CHARS // 2 else cut).rstrip() + "…"
    return ""


def _case_label(msg: MessageRow, case_row: Case) -> str:
    sender = (msg.sender_identity or "").strip()
    if "<" in sender:
        sender = sender.split("<", 1)[0].strip().strip('"') or sender
    subject = ""
    if isinstance(msg.meta, dict):
        subject = str(msg.meta.get("subject") or "").strip()
    if not subject and case_row.summary:
        subject = case_row.summary.split(".")[0].strip()
    combined = f"{sender} — {subject}" if sender and subject else sender or subject or f"Case #{case_row.id.hex[-6:]}"
    return combined[:72]


def _needs_reply_from_understanding(session: Session, company_id: UUID, msg: MessageRow) -> bool | None:
    body = session.scalar(
        select(UnderstandingRow.body).where(
            UnderstandingRow.company_id == company_id,
            UnderstandingRow.message_id == msg.id,
        )
    )
    if not isinstance(body, dict):
        return None
    try:
        parsed = Understanding.model_validate(propose.with_defaults(body))
    except Exception:
        return None
    meta = msg.meta if isinstance(msg.meta, dict) else None
    return wants_draft(parsed, msg.sender_identity, msg.channel, meta)


def _find_candidates(
    session: Session,
    company_id: UUID,
    window: tuple[datetime, datetime] | None,
    now: datetime,
) -> tuple[list[BulkCandidate], int, int]:
    """Return (candidates_needing_draft, already_drafted_count, skipped_no_reply_count)."""
    cases = list(
        session.scalars(
            select(Case)
            .where(Case.company_id == company_id, Case.state.in_(OPEN_STATES))
            .order_by(Case.id.desc())
            .limit(100)
        )
    )
    candidates: list[BulkCandidate] = []
    already_drafted = 0
    skipped_no_reply = 0

    for case_row in cases:
        latest_in = session.scalars(
            select(MessageRow)
            .join(CaseLink, CaseLink.message_id == MessageRow.id)
            .where(
                CaseLink.company_id == company_id,
                CaseLink.case_id == case_row.id,
                MessageRow.company_id == company_id,
                MessageRow.direction == Direction.inbound,
            )
            .order_by(MessageRow.sent_at.desc(), MessageRow.id.desc())
            .limit(1)
        ).first()
        if latest_in is None:
            continue

        sent_at = latest_in.sent_at
        if sent_at.tzinfo is None:
            sent_at = sent_at.replace(tzinfo=UTC)
        if window is not None and not (window[0] <= sent_at < window[1]):
            continue

        if is_owner_authored(latest_in):
            skipped_no_reply += 1
            continue

        # Check if a later outbound message already answered this inbound mail
        later_out = session.scalars(
            select(MessageRow.id)
            .join(CaseLink, CaseLink.message_id == MessageRow.id)
            .where(
                CaseLink.company_id == company_id,
                CaseLink.case_id == case_row.id,
                MessageRow.company_id == company_id,
                MessageRow.direction == Direction.outbound,
                MessageRow.sent_at > latest_in.sent_at,
            )
            .limit(1)
        ).first()
        if later_out is not None:
            skipped_no_reply += 1
            continue

        state = redraft.message_state(session, company_id, latest_in.id, now)
        if state.kind == "pending" and state.pending is not None:
            already_drafted += 1
            continue

        needs = _needs_reply_from_understanding(session, company_id, latest_in)
        if needs is False:
            skipped_no_reply += 1
            continue

        candidates.append(
            BulkCandidate(
                case_id=case_row.id,
                message_id=latest_in.id,
                label=_case_label(latest_in, case_row),
                sent_at=sent_at,
            )
        )

    return candidates, already_drafted, skipped_no_reply


def _draft_one(
    engine: Engine,
    settings: object,
    company_id: UUID,
    cand: BulkCandidate,
    *,
    guidance: str | None = None,
) -> BulkDraftedItem | None:
    """Draft a single candidate in its own DB session (safe for bounded thread-pool execution)."""
    try:
        with Session(engine) as sess:
            has_und = sess.scalars(
                select(UnderstandingRow.id)
                .where(UnderstandingRow.company_id == company_id, UnderstandingRow.message_id == cand.message_id)
                .limit(1)
            ).first()
        if has_und is None:
            understand.understand_message(engine, settings, cand.message_id)  # type: ignore[arg-type]
            with Session(engine) as sess:
                msg_row = sess.get(MessageRow, cand.message_id)
                if msg_row is not None and _needs_reply_from_understanding(sess, company_id, msg_row) is False:
                    return None

        res = propose.propose_for_message(engine, settings, cand.message_id, guidance=guidance)  # type: ignore[arg-type]
        if not res.approval_ids:
            return None
        with Session(engine) as sess:
            row = sess.execute(
                select(Approval.id, ActionRow.payload)
                .join(ActionRow, ActionRow.id == Approval.action_id)
                .where(
                    Approval.company_id == company_id,
                    Approval.id.in_(res.approval_ids),
                    ActionRow.type == ActionType.reply_draft,
                )
                .order_by(ActionRow.draft_version.desc())
                .limit(1)
            ).first()
        if row is None:
            return None
        appr_id, payload = row
        variants = (payload or {}).get("body_variants") or []
        body = str(variants[0] if variants else ((payload or {}).get("text") or ""))
        return BulkDraftedItem(
            case_id=cand.case_id,
            approval_id=appr_id,
            label=cand.label,
            first_line=_first_line(body),
        )
    except Exception as exc:
        log.warning("concierge.bulk_draft_failed", case_id=str(cand.case_id), error=str(exc))
        return None


def parse_bulk_confirm(query: str) -> Literal["all", "top3", "cancel"] | None:
    """Back-compat wrapper over `parse_checkpoint_reply`."""
    parsed = parse_checkpoint_reply(query)
    if parsed is None or parsed.action == "tweak":
        return None
    return parsed.action


def draft_from_candidates(
    ctx: Ctx,
    intent: Intent,
    candidates: list[BulkCandidate],
    already_drafted: int,
    skipped_no_reply: int,
    *,
    limit: int | None = None,
    guidance: str | None = None,
) -> StepResult:
    """Draft `candidates` (up to `limit` or `MAX_BULK_DRAFTS`) using bounded parallel workers."""
    cap = min(limit, MAX_BULK_DRAFTS) if limit is not None else MAX_BULK_DRAFTS
    to_run = candidates[:cap]
    remaining = max(0, len(candidates) - len(to_run))
    drafted: list[BulkDraftedItem] = []

    if to_run:
        workers = min(MAX_WORKERS, len(to_run))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for item in pool.map(
                lambda c: _draft_one(ctx.engine, ctx.settings, ctx.company_id, c, guidance=guidance), to_run
            ):
                if item is not None:
                    drafted.append(item)
                else:
                    skipped_no_reply += 1

    if not drafted:
        parts = []
        if already_drafted:
            parts.append(f"{already_drafted} already had a pending draft")
        if skipped_no_reply:
            parts.append(f"{skipped_no_reply} needed no reply")
        detail = f" ({', '.join(parts)})" if parts else ""
        counts = BatchCounts(
            matched=len(candidates) + already_drafted + skipped_no_reply,
            acted=0,
            skipped_existing=already_drafted,
            skipped_ineligible=skipped_no_reply,
            remaining=0,
        )
        return StepResult(
            intent,
            True,
            f"No un-drafted threads needed a reply in that range{detail}.",
            build_batch_data([], counts),
            "approvals",
        )

    counts_bits = [f"Created **{len(drafted)}** new draft{'s' if len(drafted) != 1 else ''}"]
    if already_drafted:
        counts_bits.append(f"skipped **{already_drafted}** already drafted")
    if skipped_no_reply:
        counts_bits.append(f"skipped **{skipped_no_reply}** no-reply")
    if remaining:
        counts_bits.append(f"**{remaining}** more queued for Inbox")

    lines = [" · ".join(counts_bits) + "."]
    if len(drafted) > MAX_INLINE_CARDS:
        lines.append(f"Showing the top {MAX_INLINE_CARDS} cards below — all {len(drafted)} drafts are ready in Inbox:")
    for item in drafted:
        preview = f' — "{item.first_line}"' if item.first_line else ""
        lines.append(f"- **{item.label}**{preview}")

    batch_items = [
        BatchItem(
            id=str(item.case_id),
            label=item.label,
            first_line=item.first_line,
            view_url=f"/inbox?thread=case-{item.case_id}",
            approval_id=str(item.approval_id),
        )
        for item in drafted
    ]
    counts = BatchCounts(
        matched=len(candidates) + already_drafted + skipped_no_reply,
        acted=len(drafted),
        skipped_existing=already_drafted,
        skipped_ineligible=skipped_no_reply,
        remaining=remaining,
    )
    return StepResult(
        intent,
        True,
        "\n".join(lines),
        build_batch_data(
            batch_items,
            counts,
            approval_ids=[str(item.approval_id) for item in drafted[:MAX_INLINE_CARDS]],
            view_all_url="/inbox?tab=needs_you",
            view_all_label=f"Open all {len(drafted)} in Inbox",
        ),
        "approvals",
    )


def resume_bulk_draft(ctx: Ctx, saved: dict[str, Any], choice: Literal["all", "top3"] | CheckpointParse) -> StepResult:
    """Resume a confirmed or tweaked bulk draft checkpoint stored in `conv.focus_state` without re-planning."""
    parsed = CheckpointParse(action=choice) if isinstance(choice, str) else choice
    raw_cands = filter_candidate_dicts(list(saved.get("candidates") or []), parsed)
    candidates: list[BulkCandidate] = []
    for row in raw_cands:
        try:
            candidates.append(
                BulkCandidate(
                    case_id=UUID(str(row["case_id"])),
                    message_id=UUID(str(row["message_id"])),
                    label=str(row["label"]),
                    sent_at=datetime.fromisoformat(str(row["sent_at"])),
                )
            )
        except (ValueError, KeyError, TypeError) as exc:
            log.warning("concierge.bulk_resume_bad_candidate", error=str(exc))
            continue
    already_drafted = int(saved.get("already_drafted") or 0)
    skipped_no_reply = int(saved.get("skipped_no_reply") or 0)
    limit = MAX_INLINE_CARDS if parsed.action == "top3" else MAX_BULK_DRAFTS
    return draft_from_candidates(
        ctx,
        Intent.draft_reply,
        candidates,
        already_drafted,
        skipped_no_reply,
        limit=limit,
        guidance=parsed.guidance,
    )


def draft_bulk(ctx: Ctx, step: PlanStep) -> StepResult:
    """Find all qualifying open inbound threads in the requested window. Runs immediately if <= CONFIRM_THRESHOLD;
    if > CONFIRM_THRESHOLD, pauses with findings + time/cost estimate in `pending_checkpoint`."""
    filter_text = " ".join(p for p in (step.text or "", ctx.question or "") if p).strip()
    window = parse_date_window(filter_text, ctx.now)

    with Session(ctx.engine) as session:
        candidates, already_drafted, skipped_no_reply = _find_candidates(session, ctx.company_id, window, ctx.now)

    if len(candidates) <= CONFIRM_THRESHOLD:
        return draft_from_candidates(ctx, step.intent, candidates, already_drafted, skipped_no_reply)

    batch_count = min(len(candidates), MAX_BULK_DRAFTS)
    batches = (batch_count + MAX_WORKERS - 1) // MAX_WORKERS
    est_low = max(10, batches * ESTIMATED_SEC_PER_BATCH)
    est_high = est_low + 10

    skip_bits = []
    if already_drafted:
        skip_bits.append(f"already skipped **{already_drafted}** with pending drafts")
    if skipped_no_reply:
        skip_bits.append(f"**{skipped_no_reply}** needing no reply")
    skip_text = f" ({', '.join(skip_bits)})" if skip_bits else ""

    lines = [
        f"I found **{len(candidates)}** threads needing a draft{skip_text}.",
        f"Drafting {batch_count} replies will run {batch_count} AI calls (~{est_low}–{est_high}s).",
        "",
    ]
    for cand in candidates[:MAX_BULK_DRAFTS]:
        lines.append(f"- **{cand.label}**")
    if len(candidates) > MAX_BULK_DRAFTS:
        lines.append(f"- *…and {len(candidates) - MAX_BULK_DRAFTS} more*")
    lines.append("")
    lines.append("Tap **Confirm all** or **Draft top 3**, or add tweaks like *'skip Achint, keep them formal'*.")

    pending_payload = {
        "kind": "draft_reply",
        "candidates": [
            {
                "case_id": str(c.case_id),
                "message_id": str(c.message_id),
                "label": c.label,
                "sent_at": c.sent_at.isoformat(),
            }
            for c in candidates
        ],
        "already_drafted": already_drafted,
        "skipped_no_reply": skipped_no_reply,
    }
    return StepResult(
        step.intent,
        True,
        "\n".join(lines),
        {
            "pending_checkpoint": pending_payload,
            "suggestions": [f"Confirm all {batch_count}", "Draft top 3", "Cancel"],
        },
        None,
    )
