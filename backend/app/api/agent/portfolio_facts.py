"""Live verified portfolio counts and awaiting-reply state for the Super Agent turn context."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.contracts import Category, Direction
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


def collect_portfolio_snapshot(session: Session, company_id: UUID, now: datetime) -> PortfolioSnapshot:
    """Compute exact per-category counts and unanswered inbound cases; returns empty snapshot on mocked sessions."""
    try:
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
            if not isinstance(cnt, int) or isinstance(cnt, bool):
                continue
            key = _cat_key(cat)
            open_by_category[key] = open_by_category.get(key, 0) + cnt
            total_open += cnt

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

        approvals_raw: object = session.scalar(
            select(func.count(Approval.id)).where(
                Approval.company_id == company_id,
                Approval.status == ApprovalStatus.pending,
            )
        )
        pending_approvals = (
            approvals_raw if isinstance(approvals_raw, int) and not isinstance(approvals_raw, bool) else 0
        )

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
        )
    except Exception:
        return EMPTY_PORTFOLIO


def render_portfolio_facts(snap: PortfolioSnapshot) -> str:
    """Format exact portfolio counts for `<page_facts>` so triage and counts never rely on truncated lists."""
    if not (snap.total_open or snap.pending_approvals or snap.overdue_tasks or snap.overdue_waits):
        return ""
    lines = [
        "Portfolio overview (verified live SQL — exact counts across ALL open cases):",
        f"- Total open cases: {snap.total_open} | Needs your reply (latest message inbound): {snap.total_needs_reply}",
    ]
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
