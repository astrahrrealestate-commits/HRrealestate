"""Unit tests for bulk reply drafting, >5 confirmation checkpoints, vague-edit guard, and reply clipping."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.contracts import Intent, PlanStep
from app.pipeline import concierge, concierge_bulk_drafts
from app.pipeline.concierge_base import Ctx
from app.pipeline.concierge_proposals import is_vague_edit
from app.pipeline.concierge_reply import screen_reply


def test_parse_date_window_for_weekday_and_ranges() -> None:
    # Friday 2026-12-04 10:00 Amsterdam
    now = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)
    wed = concierge_bulk_drafts.parse_date_window("mails from wednesday without a draft", now)
    assert wed is not None
    start, end = wed
    assert (end - start).total_seconds() == 86400
    assert start.astimezone(concierge_bulk_drafts.AMSTERDAM).weekday() == 2

    week = concierge_bulk_drafts.parse_date_window("for this week alone", now)
    assert week is not None
    assert (week[1] - week[0]).days == 7

    assert concierge_bulk_drafts.parse_date_window("all un-drafted threads", now) is None


def test_needs_detail_allows_bulk_draft_with_text_only() -> None:
    assert concierge.needs_detail(
        PlanStep(intent=Intent.draft_reply, case_id=None, task_ref=None, text=None, view=None)
    )
    assert not concierge.needs_detail(
        PlanStep(intent=Intent.draft_reply, case_id=None, task_ref=None, text="wednesday without draft", view=None)
    )


def test_screen_reply_clips_at_word_boundary() -> None:
    text = ("word " * 900).strip()
    out = screen_reply(text)
    assert out is not None
    assert len(out) <= 4000
    assert out.endswith("word")


def test_is_vague_edit_detects_generic_polish_only() -> None:
    assert is_vague_edit("improve this mail")
    assert is_vague_edit("can you make the draft better please?")
    assert is_vague_edit("verbeter deze mail alsjeblieft")
    assert not is_vague_edit("make it shorter")
    assert not is_vague_edit("translate to Dutch and mention the deposit")
    assert not is_vague_edit("improve the draft by adding Monday's viewing time")


def test_parse_bulk_confirm() -> None:
    assert concierge_bulk_drafts.parse_bulk_confirm("Confirm all 8") == "all"
    assert concierge_bulk_drafts.parse_bulk_confirm("go ahead") == "all"
    assert concierge_bulk_drafts.parse_bulk_confirm("Draft top 3") == "top3"
    assert concierge_bulk_drafts.parse_bulk_confirm("Cancel") == "cancel"
    assert concierge_bulk_drafts.parse_bulk_confirm("what is the rent for Grutto 53?") is None


def test_draft_bulk_runs_immediately_when_at_most_five_candidates() -> None:
    company_id = uuid4()
    now = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)
    cands = [
        concierge_bulk_drafts.BulkCandidate(
            case_id=uuid4(),
            message_id=uuid4(),
            label=f"Tenant {i} — Issue {i}",
            sent_at=now,
        )
        for i in range(4)
    ]

    def fake_draft_one(
        _engine: object, _settings: object, _cid: object, cand: concierge_bulk_drafts.BulkCandidate, **_kw: object
    ):
        return concierge_bulk_drafts.BulkDraftedItem(
            case_id=cand.case_id,
            approval_id=uuid4(),
            label=cand.label,
            first_line=f"Hi {cand.label.split(' ')[1]}, we will check this.",
        )

    ctx = Ctx(
        engine=MagicMock(),
        settings=SimpleNamespace(llm_model="fake"),
        company_id=company_id,
        question="draft for all mails from wednesday without a draft",
        now=now,
    )
    step = PlanStep(intent=Intent.draft_reply, case_id=None, task_ref=None, text="wednesday without draft", view=None)

    with (
        patch("app.pipeline.concierge_bulk_drafts.Session"),
        patch("app.pipeline.concierge_bulk_drafts._find_candidates", return_value=(cands, 2, 3)),
        patch("app.pipeline.concierge_bulk_drafts._draft_one", side_effect=fake_draft_one),
    ):
        res = concierge_bulk_drafts.draft_bulk(ctx, step)

    assert res.ok
    assert res.data is not None
    assert len(res.data["approval_ids"]) == 3
    assert len(res.data["bulk_items"]) == 4
    assert res.data["counts"]["drafted"] == 4
    assert res.data["counts"]["already_drafted"] == 2
    assert res.data["counts"]["skipped_no_reply"] == 3
    assert res.data["counts"]["remaining"] == 0
    assert "Created **4** new drafts" in res.summary
    assert "skipped **2** already drafted" in res.summary
    assert "skipped **3** no-reply" in res.summary


def test_draft_bulk_asks_confirmation_when_more_than_five_and_resumes_top3() -> None:
    company_id = uuid4()
    now = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)
    cands = [
        concierge_bulk_drafts.BulkCandidate(
            case_id=uuid4(),
            message_id=uuid4(),
            label=f"Tenant {i} — Topic {i}",
            sent_at=now,
        )
        for i in range(7)
    ]
    ctx = Ctx(
        engine=MagicMock(),
        settings=SimpleNamespace(llm_model="fake"),
        company_id=company_id,
        question="draft all this week without a draft",
        now=now,
    )
    step = PlanStep(intent=Intent.draft_reply, case_id=None, task_ref=None, text="this week without draft", view=None)

    with (
        patch("app.pipeline.concierge_bulk_drafts.Session"),
        patch("app.pipeline.concierge_bulk_drafts._find_candidates", return_value=(cands, 3, 2)),
        patch("app.pipeline.concierge_bulk_drafts._draft_one") as mock_draft,
    ):
        paused = concierge_bulk_drafts.draft_bulk(ctx, step)

    mock_draft.assert_not_called()
    assert paused.ok
    assert paused.data is not None
    assert "pending_checkpoint" in paused.data
    assert "I found **7** threads needing a draft" in paused.summary
    assert "already skipped **3** with pending drafts" in paused.summary
    assert paused.data["suggestions"] == ["Confirm all 7", "Draft top 3", "Cancel"]

    def fake_draft_one(
        _engine: object, _settings: object, _cid: object, cand: concierge_bulk_drafts.BulkCandidate, **_kw: object
    ):
        return concierge_bulk_drafts.BulkDraftedItem(
            case_id=cand.case_id,
            approval_id=uuid4(),
            label=cand.label,
            first_line=f"First line for {cand.label}",
        )

    with patch("app.pipeline.concierge_bulk_drafts._draft_one", side_effect=fake_draft_one):
        resumed = concierge_bulk_drafts.resume_bulk_draft(ctx, paused.data["pending_checkpoint"], "top3")

    assert resumed.ok
    assert resumed.data is not None
    assert len(resumed.data["bulk_items"]) == 3
    assert resumed.data["counts"]["remaining"] == 4


def test_parse_checkpoint_reply_inline_tweak_and_filter() -> None:
    parsed = concierge_bulk_drafts.parse_checkpoint_reply("skip Tenant 1, keep them formal")
    assert parsed is not None
    assert parsed.action == "tweak"
    assert "tenant 1" in parsed.skip_terms
    assert parsed.guidance is not None
    assert "formal" in parsed.guidance.lower()

    raw = [{"label": "Tenant 0 — Leak"}, {"label": "Tenant 1 — Deposit"}, {"label": "Tenant 2 — Keys"}]
    filtered = concierge_bulk_drafts.filter_candidate_dicts(raw, parsed)
    assert [r["label"] for r in filtered] == ["Tenant 0 — Leak", "Tenant 2 — Keys"]


def test_needs_detail_allows_bulk_chase_and_task_done() -> None:
    assert not concierge.needs_detail(
        PlanStep(intent=Intent.chase_now, case_id=None, task_ref=None, text="overdue waits", view=None)
    )
    assert not concierge.needs_detail(
        PlanStep(intent=Intent.task_done, case_id=None, task_ref=None, text="all leak tasks", view=None)
    )
    assert concierge.needs_detail(PlanStep(intent=Intent.chase_now, case_id=None, task_ref=None, text=None, view=None))
