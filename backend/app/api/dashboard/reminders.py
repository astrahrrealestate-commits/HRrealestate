"""Dashboard owner reminders & recurring bills API (e.g. monthly AWS, Gemini, ops tasks)."""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.api.deps import get_engine
from app.api.v1.access import require_section
from app.api.v1.auth import Principal, require_csrf, require_session
from app.core.errors import NotFoundError
from app.db.enums import TaskPriority
from app.db.models import TaskRow
from app.directory.brixx.sync import BRIXX_TZ
from app.pipeline import work_repo

router = APIRouter(
    prefix="/api/dashboard/reminders",
    tags=["dashboard"],
    dependencies=[Depends(require_section("dashboard"))],
)

RecurrenceKind = Literal["none", "monthly", "weekly"]
ReminderCategory = Literal["bill", "ops", "follow_up", "general"]


class ReminderOut(BaseModel):
    id: str
    title: str
    due_date: str | None = None
    amount_eur: float | None = None
    recurrence: RecurrenceKind = "none"
    category: str = "general"
    priority: str = "p2"
    overdue: bool = False
    due_today: bool = False


class RemindersListResponse(BaseModel):
    items: list[ReminderOut]
    total: int


class CreateReminderIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_date: str | None = Field(default=None, description="YYYY-MM-DD in company timezone")
    amount_eur: float | None = Field(default=None, ge=0, le=1_000_000)
    recurrence: RecurrenceKind = "none"
    category: ReminderCategory = "bill"
    priority: Literal["p1", "p2", "p3"] = "p2"


class CompleteReminderOut(BaseModel):
    completed_id: str
    next_reminder: ReminderOut | None = None


class SnoozeReminderIn(BaseModel):
    days: int = Field(default=1, ge=1, le=30)


def _today_local() -> date:
    return datetime.now(UTC).astimezone(BRIXX_TZ).date()


def _parse_due_date(due_str: str | None) -> datetime | None:
    if not due_str or not due_str.strip():
        return None
    try:
        d = date.fromisoformat(due_str.strip()[:10])
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid due_date; expected YYYY-MM-DD") from None
    return datetime.combine(d, time(12, 0), tzinfo=BRIXX_TZ).astimezone(UTC)


def _to_out(row: TaskRow, today: date) -> ReminderOut:
    due_local = row.due_at.astimezone(BRIXX_TZ).date() if row.due_at else None
    rec: RecurrenceKind = (
        "monthly" if row.recurrence == "monthly" else ("weekly" if row.recurrence == "weekly" else "none")
    )
    return ReminderOut(
        id=str(row.id),
        title=row.title,
        due_date=due_local.isoformat() if due_local else None,
        amount_eur=float(row.amount_eur) if row.amount_eur is not None else None,
        recurrence=rec,
        category=row.category or "general",
        priority=row.priority.value if hasattr(row.priority, "value") else str(row.priority),
        overdue=bool(due_local and due_local < today),
        due_today=bool(due_local and due_local == today),
    )


@router.get("", response_model=RemindersListResponse)
def list_reminders(
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> RemindersListResponse:
    now = datetime.now(UTC)
    today = _today_local()
    with Session(engine) as session:
        tasks = work_repo.open_tasks(session, principal.company_id, now=now)
        owner_tasks = [t for t in tasks if t.assignee == "owner" and t.source in ("reminder", "owner")]
        items = [_to_out(t, today) for t in owner_tasks]
    items.sort(key=lambda r: (not r.overdue, not r.due_today, r.due_date or "9999-12-31", r.title.lower()))
    return RemindersListResponse(items=items, total=len(items))


@router.post("", response_model=ReminderOut, status_code=201, dependencies=[Depends(require_csrf)])
def create_reminder(
    body: CreateReminderIn,
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> ReminderOut:
    title = body.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="title cannot be blank")
    due_dt = _parse_due_date(body.due_date)
    amount_dec = Decimal(f"{body.amount_eur:.2f}") if body.amount_eur is not None else None
    today = _today_local()
    with Session(engine) as session, session.begin():
        task_id = work_repo.create_task(
            session,
            principal.company_id,
            title=title,
            assignee="owner",
            source="reminder",
            due_at=due_dt,
            priority=TaskPriority(body.priority),
            recurrence=body.recurrence,
            amount_eur=amount_dec,
            category=body.category,
        )
        row = session.get_one(TaskRow, task_id)
        return _to_out(row, today)


@router.post("/{reminder_id}/done", response_model=CompleteReminderOut, dependencies=[Depends(require_csrf)])
def complete_reminder(
    reminder_id: UUID,
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> CompleteReminderOut:
    now = datetime.now(UTC)
    today = _today_local()
    try:
        with Session(engine) as session, session.begin():
            next_row = work_repo.complete_reminder(session, principal.company_id, reminder_id, at=now)
            next_out = _to_out(next_row, today) if next_row is not None else None
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Reminder not found") from None
    return CompleteReminderOut(completed_id=str(reminder_id), next_reminder=next_out)


@router.post("/{reminder_id}/snooze", status_code=204, dependencies=[Depends(require_csrf)])
def snooze_reminder(
    reminder_id: UUID,
    body: SnoozeReminderIn,
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> None:
    until = datetime.now(UTC) + timedelta(days=body.days)
    try:
        with Session(engine) as session, session.begin():
            work_repo.snooze_task(session, principal.company_id, reminder_id, until=until)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Reminder not found") from None


@router.delete("/{reminder_id}", status_code=204, dependencies=[Depends(require_csrf)])
def delete_reminder(
    reminder_id: UUID,
    engine: Annotated[Engine, Depends(get_engine)],
    principal: Annotated[Principal, Depends(require_session)],
) -> None:
    try:
        with Session(engine) as session, session.begin():
            work_repo.cancel_task(session, principal.company_id, reminder_id, at=datetime.now(UTC))
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Reminder not found") from None
