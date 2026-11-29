"""Category next actions and deterministic briefs (M13 T10).

Ranks existing pipeline and BRIXX items per business category by urgency, due date, waiting age, with ready drafts
(`approve_draft`) and flagged quotes (`quote_review`) first on a tie. Briefs are built strictly from counts.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.contracts import Category, Urgency
from app.contracts.categories import CATEGORY_LABELS, SHOWN_CATEGORIES
from app.contracts.common import Contract
from app.pipeline.next_actions_sources import (
    ActionKind,
    ActionViewer,
    NextAction,
    RankedItem,
    all_pipeline_items,
    enrich_actions,
    waiting_split,
    waiting_split_page,
)

__all__ = [
    "ActionViewer",
    "BrixxAttentionLike",
    "CategorySummary",
    "NextAction",
    "action_periods",
    "category_brief",
    "category_summaries",
    "enrich_actions",
    "matches_period",
    "next_actions",
    "ranked_actions",
    "waiting_split",
    "waiting_split_page",
]

_URGENCY_ORDER = {Urgency.emergency: 0, Urgency.high: 1, Urgency.normal: 2, Urgency.low: 3}
_TIE_PRIORITY: dict[ActionKind, int] = {
    "approve_draft": 0,
    "quote_review": 1,
    "reply_needed": 2,
    "overdue_wait": 3,
    "document_review": 4,
    "brixx_ticket": 5,
    "lease_ending": 6,
    "rent_arrears": 7,
}
_BRIXX_CATEGORY: dict[str, Category] = {
    "ticket": Category.maintenance,
    "rent": Category.finance,
    "lease": Category.legal,
}
_BRIXX_KIND: dict[str, ActionKind] = {
    "ticket": "brixx_ticket",
    "rent": "rent_arrears",
    "lease": "lease_ending",
}


class CategorySummary(Contract):
    category: Category
    label: str
    open_actions: int
    urgent: int
    emergency: int = 0


@dataclass(frozen=True)
class BrixxAttentionLike:
    id: str
    kind: str  # "ticket" | "rent" | "lease"
    title: str
    detail: str
    unit_label: str
    party_name: str
    urgent: bool
    age_days: int
    href: str


def _brixx_ranked(items: Sequence[BrixxAttentionLike], viewer: ActionViewer, now: datetime) -> list[RankedItem]:
    out: list[RankedItem] = []
    for item in items:
        if item.kind == "rent" and not viewer.money:
            continue
        cat = _BRIXX_CATEGORY.get(item.kind)
        kind = _BRIXX_KIND.get(item.kind)
        if cat is None or kind is None:
            continue
        who = viewer.party(item.party_name, "")
        where = " · ".join(p for p in (item.unit_label, who, item.detail) if p)
        due_at = (now + timedelta(days=item.age_days)) if item.kind == "lease" else None
        created = now - timedelta(days=item.age_days)
        out.append(
            RankedItem(
                NextAction(
                    id=f"brixx:{item.id}",
                    category=cat,
                    kind=kind,
                    title=item.title,
                    why=where,
                    urgency=Urgency.high if item.urgent else Urgency.normal,
                    due_at=due_at,
                    case_id=None,
                    approval_id=None,
                    prepared=None,
                    target_url=item.href,
                    last_at=None if item.kind == "lease" else created,  # a lease has an end date, no activity
                ),
                created,
            )
        )
    return out


_DUE_SOON = timedelta(days=2)


def _rank_key(item: RankedItem, now: datetime) -> tuple[int, int, float, float, int, str]:
    """Urgency, then what is overdue or due now (oldest date first), then the newest. A date far ahead is no reason
    to rank above mail that just arrived."""
    a = item.action
    due = a.due_at if a.due_at is not None and a.due_at <= now + _DUE_SOON else None
    due_ts = due.timestamp() if due is not None else 0.0
    return (
        _URGENCY_ORDER[a.urgency],
        0 if due is not None else 1,
        due_ts,
        -item.created_at.timestamp(),
        _TIE_PRIORITY[a.kind],
        a.id,
    )


def _gather(
    session: Session, company_id: UUID, viewer: ActionViewer, brixx_items: Sequence[BrixxAttentionLike], now: datetime
) -> list[RankedItem]:  # fmt: skip
    items = [*all_pipeline_items(session, company_id, viewer, now), *_brixx_ranked(brixx_items, viewer, now)]
    return sorted(items, key=lambda item: _rank_key(item, now))


_THREAD_KINDS: frozenset[ActionKind] = frozenset({"approve_draft", "reply_needed", "overdue_wait"})


def next_actions(
    session: Session,
    company_id: UUID,
    category: Category,
    viewer: ActionViewer,
    limit: int = 15,
    *,
    brixx_items: Sequence[BrixxAttentionLike] = (),
    urgency_filter: Literal["all", "emergency", "high", "low", "urgent"] = "all",
    period: str = "all",
    now: datetime | None = None,
) -> list[NextAction]:
    """The first `limit` ranked next actions of one of the six categories, enriched; empty list for `spam`."""
    ref = now or datetime.now(UTC)
    ranked = ranked_actions(
        session,
        company_id,
        category,
        viewer,
        brixx_items=brixx_items,
        urgency_filter=urgency_filter,
        period=period,
        now=ref,
    )
    return enrich_actions(session, company_id, viewer, ranked[: max(1, limit)], now=ref)


def latest_sort_ts(action: NextAction) -> float:
    """Numeric UTC timestamp for sorting NextAction by newest activity without mixing datetime/str/None."""
    stamp: datetime | str | None = action.last_at
    if stamp is None:
        return 0.0
    if isinstance(stamp, str):
        try:
            stamp = datetime.fromisoformat(stamp)
        except ValueError:
            return 0.0
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return stamp.timestamp()


def _matches_period(action: NextAction, period: str, ref: datetime) -> bool:
    from app.pipeline.next_actions_items import matches_period as _mp

    return _mp(action.last_at or action.due_at, period, ref)


def matches_period(action: NextAction, period: str, ref: datetime) -> bool:
    """Public check whether `action` falls inside `all`, `this_week`, `YYYY-MM`, or `YYYY`."""
    return _matches_period(action, period, ref)


def action_periods(actions: Sequence[NextAction]) -> list[str]:
    """Distinct `YYYY-MM` period keys present across `actions`, newest first."""
    from app.pipeline.next_actions_items import period_key

    keys = {k for a in actions if (k := period_key(a.last_at or a.due_at)) is not None}
    return sorted(keys, reverse=True)


def ranked_actions(
    session: Session,
    company_id: UUID,
    category: Category,
    viewer: ActionViewer,
    *,
    brixx_items: Sequence[BrixxAttentionLike] = (),
    urgency_filter: Literal["all", "emergency", "high", "low", "urgent"] = "all",
    sort: Literal["priority", "latest"] = "priority",
    period: str = "all",
    now: datetime | None = None,
) -> list[NextAction]:
    """Every next action of one category, ranked and not yet enriched (the brief counts them all).

    Deduplicates overlapping conversation-turn actions (`approve_draft`, `reply_needed`, `overdue_wait`) per `case_id`
    while keeping distinct artifact reviews (`quote_review`, `document_review`)."""
    if category not in SHOWN_CATEGORIES:
        return []
    ref = now or datetime.now(UTC)
    ranked: list[NextAction] = []
    seen_cases: set[UUID] = set()
    for item in _gather(session, company_id, viewer, brixx_items, ref):
        act = item.action
        if act.category is not category:
            continue
        if urgency_filter == "emergency" and act.urgency is not Urgency.emergency:
            continue
        if urgency_filter == "high" and act.urgency is not Urgency.high:
            continue
        if urgency_filter == "low" and act.urgency not in (Urgency.normal, Urgency.low):
            continue
        if urgency_filter == "urgent" and act.urgency not in (Urgency.emergency, Urgency.high):
            continue
        if act.case_id is not None and act.kind in _THREAD_KINDS:
            if act.case_id in seen_cases:
                continue
            seen_cases.add(act.case_id)
        if not _matches_period(act, period, ref):
            continue
        ranked.append(act)
    if sort == "latest":
        ranked.sort(key=latest_sort_ts, reverse=True)
    return ranked


def category_summaries(
    session: Session,
    company_id: UUID,
    viewer: ActionViewer,
    *,
    brixx_items: Sequence[BrixxAttentionLike] = (),
    now: datetime | None = None,
) -> list[CategorySummary]:
    """Counts per category in display order for the Today category tabs (thread actions deduped by case_id)."""
    ref = now or datetime.now(UTC)
    items = _gather(session, company_id, viewer, brixx_items, ref)
    total: Counter[Category] = Counter()
    urgent: Counter[Category] = Counter()
    emergency: Counter[Category] = Counter()
    seen_cases: set[tuple[Category, UUID]] = set()
    for item in items:
        cat = item.action.category
        cid = item.action.case_id
        if cid is not None and item.action.kind in _THREAD_KINDS:
            key = (cat, cid)
            if key in seen_cases:
                continue
            seen_cases.add(key)
        total[cat] += 1
        if item.action.urgency is Urgency.emergency:
            emergency[cat] += 1
        if item.action.urgency in (Urgency.emergency, Urgency.high):
            urgent[cat] += 1
    return [
        CategorySummary(
            category=cat,
            label=CATEGORY_LABELS[cat],
            open_actions=total[cat],
            urgent=urgent[cat],
            emergency=emergency[cat],
        )
        for cat in SHOWN_CATEGORIES
    ]


_PHRASES: tuple[tuple[ActionKind, str, str], ...] = (
    ("quote_review", "1 quote above market", "{n} quotes above market"),
    ("approve_draft", "1 reply ready to approve", "{n} replies ready to approve"),
    ("reply_needed", "1 message awaiting reply", "{n} messages awaiting reply"),
    ("overdue_wait", "1 overdue follow-up", "{n} overdue follow-ups"),
    ("document_review", "1 document to review", "{n} documents to review"),
    ("brixx_ticket", "1 open BRIXX ticket", "{n} open BRIXX tickets"),
    ("rent_arrears", "1 rent arrears case", "{n} rent arrears cases"),
    ("lease_ending", "1 lease ending soon", "{n} leases ending soon"),
)


def category_brief(actions: Sequence[NextAction]) -> str | None:
    """One sentence built strictly from action counts; None when nothing needs doing."""
    if not actions:
        return None
    counts = Counter(a.kind for a in actions)
    parts = [
        (one if counts[kind] == 1 else many.format(n=counts[kind])) for kind, one, many in _PHRASES if counts[kind]
    ]
    return ", ".join(parts[:3]) + "." if parts else None
