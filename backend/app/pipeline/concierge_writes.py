"""Reversible write intents of the concierge plan (tasks, standing rules, pause): they run directly and are logged.

Intents that could lead to a tenant message live in `concierge_proposals` and only create proposals.
"""

from datetime import timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.context.memory_items import record_owner_memory
from app.contracts import Intent, PlanStep
from app.core.errors import NotFoundError
from app.db.enums import MemoryKind, MemoryScope, MemoryStatus, TaskStatus
from app.db.models import TaskRow
from app.pipeline import read_work, work_repo
from app.pipeline.batch_outcome import BatchCounts, BatchItem, CheckpointParse, build_batch_data, filter_candidate_dicts
from app.pipeline.concierge_base import NEED_DETAIL, NOT_FOUND, Ctx, StepResult, failed, log_change, task_ref
from app.pipeline.concierge_sanitize import sanitize
from app.pipeline.owner_commands import parse_duration

TITLE_MAX = 200
RESUME_IN_DASHBOARD = "Use Resume in the dashboard to re-run approved items."
RULE_PROPOSED = "Saved as a proposed rule: '{text}'. Confirm it in Settings before it applies."
RULE_ALREADY_ACTIVE = "This is already one of your standing rules: '{text}'."


def _task(session: Session, ctx: Ctx, step: PlanStep) -> TaskRow | None:
    ref = task_ref(step.task_ref)
    if ref is None:
        return None
    try:
        task_id = work_repo.resolve_task(session, ctx.company_id, ref)
    except NotFoundError:
        return None
    return session.scalar(select(TaskRow).where(TaskRow.company_id == ctx.company_id, TaskRow.id == task_id))


def _local(ctx: Ctx, session: Session) -> ZoneInfo:
    return ZoneInfo(read_work.get_company(session, ctx.company_id).timezone)


def _run_task_done_candidates(
    ctx: Ctx,
    intent: Intent,
    candidates: list[dict[str, Any]],
    *,
    limit: int | None = None,
) -> StepResult:
    cap = min(limit, 20) if limit is not None else 20
    to_run = candidates[:cap]
    remaining = max(0, len(candidates) - len(to_run))
    items: list[BatchItem] = []

    with Session(ctx.engine) as session, session.begin():
        for cand in to_run:
            tid = cand["task_id"]
            from uuid import UUID

            work_repo.complete_task(session, ctx.company_id, UUID(str(tid)), at=ctx.now)
            cid = cand.get("case_id")
            view_url = f"/maintenance?ticket={cid}" if cid else "/today"
            items.append(
                BatchItem(
                    id=str(cid or tid),
                    label=str(cand["label"]),
                    first_line="Marked complete",
                    view_url=view_url,
                )
            )

    if not items:
        return StepResult(
            intent,
            True,
            "No matching open tasks found.",
            build_batch_data([], BatchCounts(0, 0)),
            "tasks",
        )

    lines = [f"Completed **{len(items)}** task{'s' if len(items) != 1 else ''}:"]
    for it in items:
        lines.append(f"- **{it.label}**")
    counts = BatchCounts(matched=len(candidates), acted=len(items), remaining=remaining)
    return StepResult(
        intent,
        True,
        "\n".join(lines),
        build_batch_data(
            items, counts, view_all_url="/maintenance", view_all_label=f"Open {len(items)} in Maintenance"
        ),
        "tasks",
    )


def resume_bulk_task_done(ctx: Ctx, saved: dict[str, Any], parsed: CheckpointParse) -> StepResult:
    raw_cands = filter_candidate_dicts(list(saved.get("candidates") or []), parsed)
    limit = 3 if parsed.action == "top3" else 20
    return _run_task_done_candidates(ctx, Intent.task_done, raw_cands, limit=limit)


def _task_done_bulk(ctx: Ctx, step: PlanStep) -> StepResult:
    raw_words = [
        w
        for w in (step.text or "").casefold().split()
        if w not in {"all", "alle", "open", "tasks", "task", "taken", "done", "close", "complete", "mark"}
    ]
    with Session(ctx.engine) as session:
        open_tasks = list(
            session.scalars(
                select(TaskRow)
                .where(TaskRow.company_id == ctx.company_id, TaskRow.status == TaskStatus.open)
                .order_by(TaskRow.due_at.asc().nulls_last(), TaskRow.id.desc())
                .limit(50)
            )
        )
        candidates: list[dict[str, Any]] = []
        for t in open_tasks:
            if raw_words and not any(w in t.title.casefold() for w in raw_words):
                continue
            candidates.append(
                {
                    "task_id": str(t.id),
                    "case_id": str(t.case_id) if t.case_id else None,
                    "label": t.title[:60],
                }
            )

    if len(candidates) <= 5:
        return _run_task_done_candidates(ctx, step.intent, candidates)

    lines = [
        f"I found **{len(candidates)}** open tasks matching your request.",
        "",
        *[f"- **{c['label']}**" for c in candidates[:12]],
        "",
        "Tap **Confirm all** or **Close top 3**, or say **Cancel**.",
    ]
    return StepResult(
        step.intent,
        True,
        "\n".join(lines),
        {
            "pending_checkpoint": {"kind": "task_done", "candidates": candidates},
            "suggestions": [f"Confirm all {min(len(candidates), 20)}", "Close top 3", "Cancel"],
        },
        None,
    )


def task_done(ctx: Ctx, step: PlanStep) -> StepResult:
    if not step.task_ref and (step.text or "").strip():
        return _task_done_bulk(ctx, step)
    with Session(ctx.engine) as session, session.begin():
        task = _task(session, ctx, step)
        if task is None:
            return failed(step, NOT_FOUND)
        work_repo.complete_task(session, ctx.company_id, task.id, at=ctx.now)
        title, task_id = task.title, task.id
    log_change(ctx, step)
    return StepResult(step.intent, True, f"Done: {title}", {"task_id": str(task_id)}, "tasks")


def task_snooze(ctx: Ctx, step: PlanStep) -> StepResult:
    try:
        duration: timedelta = parse_duration(sanitize(step.text or ""))
    except ValueError as exc:
        return failed(step, str(exc))  # the message quotes at most 12 characters of the sanitised text
    until = ctx.now + duration
    with Session(ctx.engine) as session, session.begin():
        task = _task(session, ctx, step)
        if task is None:
            return failed(step, NOT_FOUND)
        work_repo.snooze_task(session, ctx.company_id, task.id, until=until)
        title, task_id, tz = task.title, task.id, _local(ctx, session)
    log_change(ctx, step)
    data = {"task_id": str(task_id), "until": until.isoformat()}
    return StepResult(step.intent, True, f"Snoozed: {title} until {until.astimezone(tz):%a %d %b %H:%M}", data, "tasks")


def create_task(ctx: Ctx, step: PlanStep) -> StepResult:
    """An open owner task with the same title is reused, so a retried plan never adds the task twice."""
    title = sanitize(step.text or "")[:TITLE_MAX].strip()
    if not title:
        return failed(step, NEED_DETAIL)
    with Session(ctx.engine) as session, session.begin():
        existing = session.scalar(
            select(TaskRow.id).where(
                TaskRow.company_id == ctx.company_id,
                TaskRow.source == "owner",
                TaskRow.title == title,
                TaskRow.status.in_([TaskStatus.open, TaskStatus.snoozed]),
            )
        )
        task_id = existing or work_repo.create_task(
            session, ctx.company_id, title=title, assignee="owner", source="owner", case_id=ctx.handed_case
        )
    log_change(ctx, step)
    ref = work_repo.short_ref(task_id)
    lead = "Already in your Today Overview tasks" if existing else "Added to your Today Overview tasks"
    summary = (
        f"{lead}: **{title}** (`#{ref}`). Say `done #{ref}` when finished — "
        "or tap **Add to Google Calendar** below if you also want a timed calendar reminder."
    )
    return StepResult(
        step.intent,
        True,
        summary,
        {"task_id": str(task_id), "ref": ref, "calendar_prompt": f"Book calendar reminder: {title}"},
        "tasks",
    )


def rule_text(step: PlanStep) -> str:
    """The rule a `remember` step names, as it may be stored: planner output, so sanitised (links, contact details and
    amounts redacted) and trimmed; empty when nothing is left. The dashboard's rule answer uses it too."""
    return sanitize(step.text or "").strip()


def remember(ctx: Ctx, step: PlanStep) -> StepResult:
    """A standing rule (concierge/v8). Its text is planner output, so it is stored like the dashboard's rule path, never
    like the owner's typed `remember` command: sanitised, screened by `record_owner_memory` (rules that bypass approval
    or send automatically are refused) and saved as a PROPOSED company rule that Harjot confirms in Settings. The step
    never activates anything; a restated rule is merged into the stored one, so a retried step adds no second row."""
    text = rule_text(step)
    if not text:
        return failed(step, NEED_DETAIL)
    with Session(ctx.engine) as session, session.begin():
        item, message = record_owner_memory(
            session, ctx.company_id, text, scope=MemoryScope.company, kind=MemoryKind.rule, status=MemoryStatus.proposed
        )
        if item is None:
            return failed(step, message)
        stored, status, memory_id = item.text, item.status, str(item.id)
    log_change(ctx, step)
    lead = RULE_ALREADY_ACTIVE if status is MemoryStatus.active else RULE_PROPOSED
    data = {"memory_id": memory_id, "status": status.value}
    return StepResult(step.intent, True, lead.format(text=stored), data, None)


def pause(ctx: Ctx, step: PlanStep) -> StepResult:
    with Session(ctx.engine) as session, session.begin():
        read_work.get_company(session, ctx.company_id).paused = True
    log_change(ctx, step)
    return StepResult(step.intent, True, "Paused: no new proposals until you resume.", {"paused": True}, None)


def resume(ctx: Ctx, step: PlanStep) -> StepResult:
    """Resuming must re-run approved actions, which only the dashboard's resume endpoint does; no change here."""
    return StepResult(step.intent, False, RESUME_IN_DASHBOARD, None, None)
