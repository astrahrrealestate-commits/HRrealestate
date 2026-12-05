"""Unit tests for standalone Gmail forwarding safety (no tenant fallback, no thread_id)."""

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.contracts import ActionType
from app.sender.errors import SendBlockedError
from app.sender.gmail_reply import gmail_draft
from app.sender.gmail_target import forward_recipient, is_forward
from app.sender.tenant_plans import tenant_gmail


def _action(payload: dict[str, object]) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        company_id=uuid4(),
        case_id=uuid4(),
        type=ActionType.reply_draft,
        payload=payload,
    )


def test_is_forward_and_forward_recipient_require_explicit_owner_to() -> None:
    act = _action({"channel": "gmail", "forward": True})
    assert is_forward(act) is True  # type: ignore[arg-type]
    with pytest.raises(SendBlockedError, match="explicit recipient"):
        forward_recipient(act)  # type: ignore[arg-type]

    act_ok = _action({"channel": "gmail", "forward": True, "owner_to": "plumber@example.nl"})
    assert forward_recipient(act_ok) == "plumber@example.nl"  # type: ignore[arg-type]


def test_gmail_draft_and_tenant_gmail_build_unthreaded_forward_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    act = _action(
        {
            "channel": "gmail",
            "forward": True,
            "owner_to": "plumber@example.nl",
            "cc": ["manager@example.nl"],
            "bcc": ["audit@example.nl"],
            "subject": "Fwd: Bathroom ceiling leak",
            "send_mode": "send",
        }
    )
    monkeypatch.setattr("app.sender.gmail_reply.latest_inbound", lambda *_a, **_kw: None)
    monkeypatch.setattr("app.sender.tenant_plans.latest_inbound", lambda *_a, **_kw: None)

    session = MagicMock()
    session.scalar.return_value = "beheer@hrrealestate.nl"

    draft_plan = gmail_draft(session, act, "FYI see photo", "k-1")  # type: ignore[arg-type]
    assert draft_plan.target == "plumber@example.nl"
    assert draft_plan.draft is not None
    assert draft_plan.draft.thread_id == ""
    assert draft_plan.draft.in_reply_to is None
    assert draft_plan.draft.references is None
    assert draft_plan.draft.subject == "Fwd: Bathroom ceiling leak"
    assert draft_plan.draft.cc == ("manager@example.nl",)
    assert draft_plan.draft.bcc == ("audit@example.nl",)

    send_plan = tenant_gmail(session, act, "FYI see photo", "k-2")  # type: ignore[arg-type]
    assert send_plan.tenant_send is True
    assert send_plan.force_send is True
    assert send_plan.target == "plumber@example.nl"
    assert send_plan.draft is not None
    assert send_plan.draft.thread_id == ""
    assert send_plan.draft.subject == "Fwd: Bathroom ceiling leak"
