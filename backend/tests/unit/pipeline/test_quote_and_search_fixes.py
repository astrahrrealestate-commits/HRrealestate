"""Unit tests for quote_reader/v3 review_notes and create_task Today Overview wording."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import Engine

from app.contracts.concierge import Intent, PlanStep
from app.contracts.finance import ExtractedQuote
from app.core.settings import Settings
from app.llm.agents.quote_reader import QUOTE_READER
from app.pipeline import concierge_writes
from app.pipeline.concierge import Ctx

COMPANY = uuid4()
NOW = datetime(2026, 12, 4, 12, 55, tzinfo=UTC)


def _settings() -> Settings:
    return Settings(database_url="postgresql+psycopg://u:p@localhost:1/db", env="test", _env_file=None)  # type: ignore[arg-type]


def test_quote_reader_uses_v3_and_extracted_quote_supports_review_notes() -> None:
    assert QUOTE_READER.prompt.key == "quote_reader/v3"

    flagged_quote = ExtractedQuote.model_validate(
        {
            "lines": [],
            "total": None,
            "quote_date": None,
            "work_date": None,
            "vat_included": None,
            "is_quote": True,
            "review_notes": [
                "Open stelpost: steiger € 35.000",
                "Missing insulation material and Rc-waarde (needed for ISDE)",
            ],
        }
    )
    assert len(flagged_quote.review_notes) == 2


def test_create_task_summary_explains_today_overview_and_calendar_option(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_session = MagicMock()
    fake_session.scalar.return_value = None
    fake_session.add.side_effect = lambda obj: setattr(obj, "id", uuid4())
    factory = MagicMock()
    factory.return_value.__enter__.return_value = fake_session
    monkeypatch.setattr(concierge_writes, "Session", factory)

    ctx = Ctx(engine=MagicMock(spec=Engine), settings=_settings(), company_id=COMPANY, now=NOW, question="q")
    step = PlanStep(intent=Intent.create_task, case_id=None, task_ref=None, text="Reply to Ansh tomorrow", view=None)
    result = concierge_writes.create_task(ctx, step)

    assert result.ok is True
    assert result.summary.startswith("Added to your Today Overview tasks: **Reply to Ansh tomorrow** (`#")
    assert "Add to Google Calendar" in result.summary


def test_create_task_duplicate_summary_mentions_today_overview(monkeypatch: pytest.MonkeyPatch) -> None:
    existing = MagicMock()
    existing.id = uuid4()
    existing.title = "Reply to Ansh tomorrow"

    fake_session = MagicMock()
    fake_session.scalar.return_value = existing
    factory = MagicMock()
    factory.return_value.__enter__.return_value = fake_session
    monkeypatch.setattr(concierge_writes, "Session", factory)

    ctx = Ctx(engine=MagicMock(spec=Engine), settings=_settings(), company_id=COMPANY, now=NOW, question="q")
    step = PlanStep(intent=Intent.create_task, case_id=None, task_ref=None, text="Reply to Ansh tomorrow", view=None)
    result = concierge_writes.create_task(ctx, step)

    assert result.ok is True
    assert result.summary.startswith("Already in your Today Overview tasks: **Reply to Ansh tomorrow** (`#")
    assert "Add to Google Calendar" in result.summary
