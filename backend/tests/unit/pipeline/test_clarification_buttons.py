"""Unit tests for complex-task clarification buttons, suggestion pill cleanup, and calendar slot options."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.api.agent import calendar_step, result_cards
from app.api.agent.cards import PreviewCardData
from app.channels.calendar import CalendarUnavailableError, TimeSlot
from app.contracts import Intent, PlanStep
from app.core.localtime import AMSTERDAM
from app.db.enums import PersonKind
from app.db.models import Person, Unit
from app.pipeline.concierge_base import StepResult
from app.pipeline.concierge_entities import Entities, Entity


def test_suggestions_strips_quotes_commas_and_hides_make_it_shorter_without_draft() -> None:
    no_draft = result_cards.suggestions(['"Make it shorter",', "  'List active leases'; ", "Show open tickets"], [])
    assert no_draft == ["List active leases", "Show open tickets", "What should I do first?"]

    draft_card = PreviewCardData(type="draft_message", channel="gmail", unitLabel="42-C")
    with_draft = result_cards.suggestions(['"Make it shorter",', "What should I do first?"], [draft_card])
    assert with_draft[0] == "Make it shorter"


def test_bare_vague_prompts_emit_no_clarification_buttons() -> None:
    empty = Entities((), (), ())
    for q in ("reply to him", "send a message", "mark it done", "chase them"):
        res = [StepResult(Intent.clarify, True, "Who would you like to reply to?", None, None)]
        assert result_cards.clarification_buttons(q, res, empty, "Who would you like to reply to?") == []


def test_complex_clarification_with_multiple_entities_emits_clickable_buttons() -> None:
    c1, c2 = uuid4(), uuid4()
    entities = Entities((), (), (Entity(c1, "Jan de Vries · Zeestraat 7"), Entity(c2, "Jan Smit · Dorpsstraat 54")))
    res = [StepResult(Intent.clarify, True, "Which Jan's quote should I check?", None, None)]
    buttons = result_cards.clarification_buttons(
        "Check Jan's quote and draft a pushback email",
        res,
        entities,
        "Which Jan's quote should I check?",
    )
    assert len(buttons) == 2
    assert all(b.actionType == "query" for b in buttons)
    assert buttons[0].label == "Jan de Vries · Zeestraat 7"
    assert f"#{str(c1)[-6:]}" in buttons[0].payload


def test_compose_mail_open_cases_emits_thread_and_new_email_buttons() -> None:
    cid = uuid4()
    res = [
        StepResult(
            Intent.compose_mail,
            True,
            "Lotte Jansen already has an open thread.",
            {
                "needs_recipient": True,
                "person_name": "Lotte Jansen",
                "open_cases": [{"case_id": str(cid), "summary": "VvE meeting minutes"}],
            },
            None,
        )
    ]
    buttons = result_cards.clarification_buttons(
        "send an email to Lotte about updates",
        res,
        Entities((), (), ()),
        res[0].summary,
    )
    assert [b.label for b in buttons] == ["Reply: VvE meeting minutes", "Start a new email"]
    assert all(b.actionType == "query" for b in buttons)


def test_complex_options_in_clarify_text_emit_buttons() -> None:
    text = "How should I prepare the response?\n1. Send polite reminder\n2. Draft formal notice"
    res = [StepResult(Intent.answer, True, text, None, None)]
    buttons = result_cards.clarification_buttons(
        "Check the arrears for Dorpsstraat 54 and tell me what options we have",
        res,
        Entities((), (), ()),
        text,
    )
    assert [b.label for b in buttons] == ["Send polite reminder", "Draft formal notice"]
    assert all(b.actionType == "query" for b in buttons)


def test_calendar_step_ambiguous_and_missing_time_emit_query_buttons() -> None:
    cid = uuid4()
    p1 = Person(id=uuid4(), company_id=cid, kind=PersonKind.contractor, display_name="Jan Smit")
    p2 = Person(id=uuid4(), company_id=cid, kind=PersonKind.contractor, display_name="Jan Bos")
    sess = MagicMock()
    sess.__enter__.return_value = sess
    with (
        patch.object(calendar_step, "Session", return_value=sess),
        patch.object(calendar_step, "people_matching", return_value=[p1, p2]),
    ):
        step = PlanStep(
            intent=Intent.calendar,
            case_id=None,
            task_ref=None,
            text="book plumber tomorrow at 10:00",
            view=None,
            calendar_action="book",
            person="Jan",
        )
        _, _, amb_btns, _ = calendar_step.resolve_calendar(step, MagicMock(), cid)
    assert [b.label for b in amb_btns] == ["Jan Smit", "Jan Bos"]
    assert all(b.actionType == "query" for b in amb_btns)

    future_day = (datetime.now(UTC) + timedelta(days=5)).astimezone(AMSTERDAM).date()
    while future_day.weekday() >= 5:
        future_day += timedelta(days=1)
    busy_09 = TimeSlot(
        start_time=datetime(future_day.year, future_day.month, future_day.day, 9, 0, tzinfo=AMSTERDAM),
        end_time=datetime(future_day.year, future_day.month, future_day.day, 10, 0, tzinfo=AMSTERDAM),
    )
    unit = Unit(id=uuid4(), company_id=cid, address="Lijnbaansgracht 9-C")
    cal_client = MagicMock()
    cal_client.check_free_busy.return_value = [busy_09]

    with (
        patch.object(calendar_step, "Session", return_value=sess),
        patch.object(calendar_step, "people_matching", return_value=[p1]),
        patch.object(calendar_step, "units_matching", return_value=[unit]),
        patch.object(calendar_step, "planned_window", return_value=(None, "time")),
        patch.object(calendar_step, "get_calendar_client", return_value=cal_client),
    ):
        step2 = PlanStep(
            intent=Intent.calendar,
            case_id=None,
            task_ref=None,
            text="book Jan Smit at Lijnbaansgracht 9-C",
            view=None,
            calendar_action="book",
            person="Jan Smit",
            place="Lijnbaansgracht 9-C",
            on=future_day.isoformat(),
        )
        _, _, slot_btns, _ = calendar_step.resolve_calendar(step2, MagicMock(), cid)
    # 09:00 is busy, so first open slot starts at 10:00 and labels show full day, date & time
    assert [b.label for b in slot_btns] == [
        f"{future_day:%a %d %b} · 10:00",
        f"{future_day:%a %d %b} · 11:00",
        f"{future_day:%a %d %b} · 13:00",
    ]
    assert all(
        b.actionType == "query"
        and future_day.isoformat() in (b.payload or "")
        and "Jan Smit" in (b.payload or "")
        and "Lijnbaansgracht 9-C" in (b.payload or "")
        for b in slot_btns
    )

    with (
        patch.object(calendar_step, "Session", return_value=sess),
        patch.object(calendar_step, "people_matching", return_value=[p1]),
        patch.object(calendar_step, "planned_window", return_value=(None, "both")),
        patch.object(
            calendar_step,
            "get_calendar_client",
            side_effect=CalendarUnavailableError("Google Calendar is not connected."),
        ),
    ):
        ans_unavail, _, unavail_btns, _ = calendar_step.resolve_calendar(
            PlanStep(
                intent=Intent.calendar,
                case_id=None,
                task_ref=None,
                text="create calendar invite for Jan",
                view=None,
                calendar_action="book",
                person="Jan",
            ),
            MagicMock(),
            cid,
        )
    assert "Google Calendar is not connected" in (ans_unavail or "")
    assert len(unavail_btns) == 1
    assert unavail_btns[0].label == "Connect Google in Connections"
    assert unavail_btns[0].actionType == "navigate"
    assert unavail_btns[0].payload == "/settings?group=channels"
