"""Unit tests for thread status safeguards against draftless automated/notice threads (Bug 24)."""

from app.context.thread_state import action_blocks_fyi, effective_requires_reply, is_automated_inbound
from app.contracts import ActionType, Channel
from app.db.enums import ActionStatus


def test_automated_inbound_signals_force_requires_reply_false() -> None:
    assert is_automated_inbound("no-reply@accounts.google.com", Channel.gmail, {}) is True
    assert is_automated_inbound("mailer-daemon@googlemail.com", Channel.gmail, {}) is True
    assert is_automated_inbound("bank@rabobank.nl", Channel.gmail, {"auto_submitted": "auto-replied"}) is True
    assert (
        effective_requires_reply(True, sender_identity="noreply@signhost.com", channel=Channel.gmail, meta={}) is False
    )
    assert (
        effective_requires_reply(
            True,
            sender_identity="tenant@example.nl",
            channel=Channel.gmail,
            meta={"subject": "Automatisch antwoord: Afwezig"},
        )
        is False
    )
    assert effective_requires_reply(True, sender_identity="tenant@example.nl", channel=Channel.gmail, meta={}) is True


def test_non_draft_actions_do_not_hold_thread_without_draft_in_needs_approval() -> None:
    assert action_blocks_fyi(ActionType.update_case_state, ActionStatus.pending_approval) is False
    assert action_blocks_fyi(ActionType.notify_owner, ActionStatus.pending_approval) is False
    assert action_blocks_fyi(ActionType.escalate, ActionStatus.pending_approval) is False
    assert action_blocks_fyi(ActionType.create_reminder, ActionStatus.pending_approval) is False
    assert action_blocks_fyi(ActionType.calendar_event, ActionStatus.pending_approval) is False
    assert action_blocks_fyi(ActionType.reply_draft, ActionStatus.exception) is True
    assert action_blocks_fyi(ActionType.request_contractor, ActionStatus.pending_approval) is True
