"""Live verified portfolio counts and awaiting-reply state for the Super Agent turn context."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TypeGuard
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.contracts import Category, Direction, Urgency
from app.core.localtime import AMSTERDAM, local_timeline_bounds, timeline_bucket
from app.db.enums import ApprovalStatus
from app.db.models import Approval, Case, CaseLink, MessageRow
from app.pipeline import case_repo, work_repo

CATEGORY_LABELS: dict[str, str] = {
    Category.maintenance.value: "Maintenance",
    Category.new_projects.value: "New Projects",
    Category.finance.value: "Finance",
    Category.legal.value: "Legal",
    Category.business.value: "Business",
    Category.administration.value: "Administration",
}


@dataclass(frozen=True)
class PortfolioSnapshot:
    """Verified live SQL counts across all non-spam open cases and today's queues."""

    total_open: int
    open_by_category: dict[str, int]
    total_needs_reply: int
    needs_reply_by_category: dict[str, int]
    awaiting_reply_case_ids: frozenset[UUID]
    pending_approvals: int
    overdue_tasks: int
    overdue_waits: int
    inbound_mails_today: int = 0
    open_today: int = 0
    urgent_today: int = 0
    approvals_today: int = 0
    open_past_30d: int = 0
    urgent_past_30d: int = 0
    approvals_past_30d: int = 0
    open_older: int = 0
    urgent_older: int = 0
    approvals_older: int = 0


EMPTY_PORTFOLIO = PortfolioSnapshot(
    total_open=0,
    open_by_category={},
    total_needs_reply=0,
    needs_reply_by_category={},
    awaiting_reply_case_ids=frozenset(),
    pending_approvals=0,
    overdue_tasks=0,
    overdue_waits=0,
)


def _cat_key(raw: object) -> str:
    return getattr(raw, "value", str(raw)).strip().lower()


def _is_int(val: object) -> TypeGuard[int]:
    return isinstance(val, int) and not isinstance(val, bool)


def collect_portfolio_snapshot(
    session: Session, company_id: UUID, now: datetime, tz: ZoneInfo = AMSTERDAM
) -> PortfolioSnapshot:
    """Compute exact per-category counts, timeline buckets, and unanswered inbound cases."""
    try:
        today_start, tomorrow_start, thirty_days_ago = local_timeline_bounds(now, tz)
        cat_rows = session.execute(
            select(Case.category, func.count(Case.id))
            .where(
                Case.company_id == company_id,
                Case.state.in_(case_repo.OPEN_STATES),
                Case.category != Category.spam,
            )
            .group_by(Case.category)
        ).all()
        open_by_category: dict[str, int] = {}
        total_open = 0
        for cat, cnt in cat_rows:
            if not _is_int(cnt):
                continue
            key = _cat_key(cat)
            open_by_category[key] = open_by_category.get(key, 0) + cnt
            total_open += cnt

        case_age_rows = session.execute(
            select(Case.opened_at, Case.urgency).where(
                Case.company_id == company_id,
                Case.state.in_(case_repo.OPEN_STATES),
                Case.category != Category.spam,
            )
        ).all()
        open_today = urgent_today = open_past_30d = urgent_past_30d = open_older = urgent_older = 0
        for opened_at, urgency in case_age_rows:
            bucket = timeline_bucket(opened_at, today_start, thirty_days_ago)
            is_urgent = urgency in (Urgency.emergency, Urgency.high)
            if bucket == "today":
                open_today += 1
                if is_urgent:
                    urgent_today += 1
            elif bucket == "past_30d":
                open_past_30d += 1
                if is_urgent:
                    urgent_past_30d += 1
            else:
                open_older += 1
                if is_urgent:
                    urgent_older += 1

        inbound_raw: object = session.scalar(
            select(func.count(MessageRow.id)).where(
                MessageRow.company_id == company_id,
                MessageRow.direction == Direction.inbound,
                MessageRow.sent_at >= today_start,
                MessageRow.sent_at < tomorrow_start,
            )
        )
        inbound_mails_today = int(inbound_raw) if _is_int(inbound_raw) else 0

        latest_ranked = (
            select(
                CaseLink.case_id.label("case_id"),
                MessageRow.direction.label("direction"),
                func.row_number()
                .over(
                    partition_by=CaseLink.case_id,
                    order_by=(MessageRow.sent_at.desc(), MessageRow.id.desc()),
                )
                .label("rn"),
            )
            .join(MessageRow, MessageRow.id == CaseLink.message_id)
            .where(CaseLink.company_id == company_id)
            .subquery()
        )
        reply_rows = session.execute(
            select(Case.id, Case.category)
            .join(latest_ranked, latest_ranked.c.case_id == Case.id)
            .where(
                Case.company_id == company_id,
                Case.state.in_(case_repo.OPEN_STATES),
                Case.category != Category.spam,
                latest_ranked.c.rn == 1,
                latest_ranked.c.direction == Direction.inbound,
            )
        ).all()
        awaiting_ids: set[UUID] = set()
        needs_reply_by_category: dict[str, int] = {}
        for raw_cid, cat in reply_rows:
            cid: object = raw_cid
            if not isinstance(cid, UUID):
                continue
            awaiting_ids.add(cid)
            key = _cat_key(cat)
            needs_reply_by_category[key] = needs_reply_by_category.get(key, 0) + 1

        approval_dates = session.scalars(
            select(Approval.created_at).where(
                Approval.company_id == company_id,
                Approval.status == ApprovalStatus.pending,
            )
        ).all()
        approvals_today = approvals_past_30d = approvals_older = 0
        for created_at in approval_dates:
            bucket = timeline_bucket(created_at, today_start, thirty_days_ago)
            if bucket == "today":
                approvals_today += 1
            elif bucket == "past_30d":
                approvals_past_30d += 1
            else:
                approvals_older += 1
        pending_approvals = approvals_today + approvals_past_30d + approvals_older

        open_tasks = work_repo.open_tasks(session, company_id, now=now)
        overdue_tasks = sum(1 for t in open_tasks if t.due_at is not None and t.due_at < now)
        overdue_waits = len(work_repo.overdue_waits(session, company_id, now))

        return PortfolioSnapshot(
            total_open=total_open,
            open_by_category=open_by_category,
            total_needs_reply=len(awaiting_ids),
            needs_reply_by_category=needs_reply_by_category,
            awaiting_reply_case_ids=frozenset(awaiting_ids),
            pending_approvals=pending_approvals,
            overdue_tasks=overdue_tasks,
            overdue_waits=overdue_waits,
            inbound_mails_today=inbound_mails_today,
            open_today=open_today,
            urgent_today=urgent_today,
            approvals_today=approvals_today,
            open_past_30d=open_past_30d,
            urgent_past_30d=urgent_past_30d,
            approvals_past_30d=approvals_past_30d,
            open_older=open_older,
            urgent_older=urgent_older,
            approvals_older=approvals_older,
        )
    except Exception:
        return EMPTY_PORTFOLIO


def render_portfolio_facts(snap: PortfolioSnapshot) -> str:
    """Format exact portfolio counts for `<page_facts>` so triage and counts never rely on truncated lists."""
    has_timeline = any(
        (
            snap.inbound_mails_today,
            snap.open_today,
            snap.open_past_30d,
            snap.open_older,
            snap.approvals_today,
            snap.approvals_past_30d,
            snap.approvals_older,
        )
    )
    if not (snap.total_open or snap.pending_approvals or snap.overdue_tasks or snap.overdue_waits or has_timeline):
        return ""
    lines = [
        "Portfolio overview (verified live SQL — exact counts across ALL open cases):",
        f"- Total open cases: {snap.total_open} | Needs your reply (latest message inbound): {snap.total_needs_reply}",
    ]
    if has_timeline:
        lines.extend(
            [
                "- Timeline split (company timezone):",
                f"  * Today: {snap.inbound_mails_today} inbound mails, {snap.open_today} new open cases "
                f"({snap.urgent_today} urgent), {snap.approvals_today} approvals waiting",
                f"  * Past 30 days (1-30d ago): {snap.open_past_30d} open cases "
                f"({snap.urgent_past_30d} urgent), {snap.approvals_past_30d} approvals waiting",
                f"  * Older backlog (>30d ago): {snap.open_older} open cases "
                f"({snap.urgent_older} urgent), {snap.approvals_older} approvals waiting",
            ]
        )
    if snap.open_by_category:
        lines.append("- Breakdown by category:")
        ordered = sorted(
            snap.open_by_category.items(),
            key=lambda kv: (-snap.needs_reply_by_category.get(kv[0], 0), -kv[1], kv[0]),
        )
        for key, open_cnt in ordered:
            label = CATEGORY_LABELS.get(key, key.replace("_", " ").title())
            reply_cnt = snap.needs_reply_by_category.get(key, 0)
            lines.append(f"  * {label}: {open_cnt} open, {reply_cnt} needing your reply")
    lines.append(
        f"- Operational queue: {snap.pending_approvals} pending approvals, "
        f"{snap.overdue_tasks} overdue tasks, {snap.overdue_waits} overdue follow-ups."
    )
    if snap.total_needs_reply == 0 and snap.overdue_tasks == 0 and snap.overdue_waits == 0:
        lines.append(
            "- Queue status: No inbound tenant or contractor messages need a reply, "
            "and no tasks or follow-ups are overdue."
        )
    return "\n".join(lines)
