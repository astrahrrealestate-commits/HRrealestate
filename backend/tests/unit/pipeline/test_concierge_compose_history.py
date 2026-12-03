"""The dashboard sends the message being answered as the last history line: it is never an "earlier" turn."""

from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

from app.contracts import ConciergePlan
from app.pipeline import concierge_proposals as cp
from app.pipeline.concierge_base import Ctx
from app.pipeline.draft_guidance import guidance_for

NOW = datetime(2026, 12, 3, tzinfo=UTC)
CURRENT = "send it to Joost Bakker please"
EARLIER = "write that the spare keys are ready at the office"


def _ctx(history: tuple[str, ...], **chosen: bool) -> Ctx:
    plan = ConciergePlan(in_scope=True, steps=[], reply=None, **chosen)  # type: ignore[arg-type]
    return Ctx(MagicMock(), MagicMock(), uuid4(), NOW, CURRENT, history=history, plan=plan)


def test_the_message_being_answered_is_not_an_earlier_turn() -> None:
    ctx = _ctx((f"Owner: {EARLIER}", "Agent: Who is it for?", f"Owner: {CURRENT}"))
    assert cp._owner_turns(ctx) == [EARLIER]


def test_content_given_earlier_is_taken_from_the_earlier_turn(monkeypatch: object) -> None:
    monkeypatch.setattr(cp, "_resolve_copy_hints", lambda _s, _c, words: ([], [], words))  # type: ignore[attr-defined]
    ctx = _ctx((f"Owner: {EARLIER}", f"Owner: {CURRENT}"), content_earlier=True)
    topic, _, _ = cp._resolve_compose_topic(
        MagicMock(), ctx, CURRENT, cp._owner_turns(ctx), "Joost Bakker", guidance_for(CURRENT), []
    )
    assert "spare keys" in topic


def test_with_nothing_earlier_the_leftover_words_are_not_a_mail(monkeypatch: object) -> None:
    monkeypatch.setattr(cp, "_resolve_copy_hints", lambda _s, _c, words: ([], [], words))  # type: ignore[attr-defined]
    ctx = _ctx((f"Owner: {CURRENT}",), content_earlier=True)
    topic, _, used = cp._resolve_compose_topic(
        MagicMock(), ctx, CURRENT, cp._owner_turns(ctx), "Joost Bakker", guidance_for(CURRENT), []
    )
    assert not cp._has_content(ctx, topic, used)
