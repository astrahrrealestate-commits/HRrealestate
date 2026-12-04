from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

from app.db.enums import TaskPriority, TaskStatus
from app.db.models import TaskRow
from app.pipeline.work_repo import advance_due_date, complete_reminder


def test_advance_due_date_clamps_month_end_and_advances_weekly() -> None:
    jan_31 = datetime(2026, 1, 31, 12, 0, tzinfo=UTC)
    assert advance_due_date(jan_31, "monthly", now=jan_31) == datetime(2026, 2, 28, 12, 0, tzinfo=UTC)
    assert advance_due_date(jan_31, "weekly", now=jan_31) == datetime(2026, 2, 7, 12, 0, tzinfo=UTC)
    assert advance_due_date(jan_31, "none", now=jan_31) is None


def test_complete_reminder_rolls_monthly_bill_to_next_month() -> None:
    cid = uuid4()
    tid = uuid4()
    due = datetime(2026, 12, 5, 11, 0, tzinfo=UTC)
    task = TaskRow(
        id=tid,
        company_id=cid,
        title="Pay AWS bill",
        assignee="owner",
        source="reminder",
        due_at=due,
        priority=TaskPriority.p2,
        status=TaskStatus.open,
        recurrence="monthly",
        amount_eur=Decimal("142.50"),
        category="bill",
    )
    session = MagicMock()
    session.scalar.return_value = task

    now = datetime(2026, 12, 4, 16, 0, tzinfo=UTC)
    next_task = complete_reminder(session, cid, tid, at=now)

    assert task.status == TaskStatus.done
    assert task.done_at == now
    assert next_task is not None
    assert next_task.title == "Pay AWS bill"
    assert next_task.recurrence == "monthly"
    assert next_task.amount_eur == Decimal("142.50")
    assert next_task.due_at == datetime(2027, 1, 5, 11, 0, tzinfo=UTC)
    session.add.assert_called_once_with(next_task)
    session.flush.assert_called_once()


def test_complete_reminder_one_time_does_not_roll_forward() -> None:
    cid = uuid4()
    tid = uuid4()
    task = TaskRow(
        id=tid,
        company_id=cid,
        title="Renew parking permit",
        assignee="owner",
        source="reminder",
        due_at=None,
        priority=TaskPriority.p2,
        status=TaskStatus.open,
        recurrence="none",
        category="ops",
    )
    session = MagicMock()
    session.scalar.return_value = task

    now = datetime(2026, 12, 4, 16, 0, tzinfo=UTC)
    next_task = complete_reminder(session, cid, tid, at=now)

    assert task.status == TaskStatus.done
    assert next_task is None
    session.add.assert_not_called()
