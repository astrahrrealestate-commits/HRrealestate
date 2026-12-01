"""Recipients the owner typed in the send dialog, and brand-new mail with no thread (ADR 0022)."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from app.contracts import ActionType, OutboundMode
from app.db.models import ActionRow, CaseLink, ChannelIdentity, Company, Send
from app.sender.execute import execute_action
from app.sender.targets import SendBlockedError, assert_allowed, plan_for
from tests.integration.send_mode_support import (
    OWNER_MAIL,
    REPLY,
    TENANT_MAIL,
    TENANT_NR,
    Env,
    approved,
    assert_blocked,
    make_env,
    send_count,
    set_company,
    set_rows,
)

pytestmark = pytest.mark.integration
OTHER, COPY, HIDDEN = "nieuw@example.test", "kopie@example.test", "stil@example.test"
NEW_MAIL: dict[str, Any] = {**REPLY, "subject": "HR Real Estate — Sanne", "compose": True, "compose_to": TENANT_MAIL}


@pytest.fixture
def env(migrated_engine: Engine, committed_company: Company) -> Env:
    return make_env(migrated_engine, committed_company)


def _no_inbound(env: Env) -> None:
    with Session(env.engine) as s, s.begin():
        s.execute(delete(CaseLink).where(CaseLink.company_id == env.company_id))


def _target(env: Env) -> str | None:
    with Session(env.engine) as s:
        return s.scalar(select(Send.target).where(Send.company_id == env.company_id))


def test_a_typed_to_replaces_the_contact_and_stays_in_the_thread(env: Env) -> None:
    action_id = approved(env, ActionType.reply_draft, {**REPLY, "owner_to": OTHER})
    assert execute_action(env.deps, action_id, 1).status == "sent"
    [req] = env.replies.replies
    assert (req.to, req.thread_id, _target(env)) == (OTHER, "thr-1", OTHER)


def test_cc_and_bcc_reach_the_provider_request(env: Env) -> None:
    action_id = approved(env, ActionType.reply_draft, {**REPLY, "cc": [COPY], "bcc": [HIDDEN]})
    assert execute_action(env.deps, action_id, 1).status == "sent"
    [req] = env.replies.replies
    assert (req.to, req.cc, req.bcc) == (TENANT_MAIL, (COPY,), (HIDDEN,))


def test_a_typed_to_that_is_not_an_address_is_blocked(env: Env) -> None:
    assert_blocked(env, approved(env, ActionType.reply_draft, {**REPLY, "owner_to": "geen adres"}), "not an email")
    assert send_count(env) == 0


def test_the_plan_is_not_trusted_for_a_typed_recipient(env: Env) -> None:
    action_id = approved(env, ActionType.reply_draft, {**REPLY, "owner_to": OTHER, "cc": [COPY]})
    with Session(env.engine) as s:
        action = s.get_one(ActionRow, action_id)
        plan = plan_for(s, action, 1, "k", send_mode=True, now=action.created_at)
        assert plan.draft is not None
        assert_allowed(s, env.company_id, plan)
        moved = replace(plan, target=COPY, draft=replace(plan.draft, to=COPY))
        widened = replace(plan, draft=replace(plan.draft, cc=(COPY, HIDDEN)))
        for tampered in (moved, widened):
            with pytest.raises(SendBlockedError):
                assert_allowed(s, env.company_id, tampered)


def test_new_mail_without_any_inbound_is_sent_with_its_own_subject(env: Env) -> None:
    _no_inbound(env)
    action_id = approved(env, ActionType.reply_draft, NEW_MAIL)
    assert execute_action(env.deps, action_id, 1).status == "sent"
    assert execute_action(env.deps, action_id, 1).status == "already"
    [req] = env.replies.replies
    assert (req.to, req.thread_id, req.subject) == (TENANT_MAIL, "", "HR Real Estate — Sanne")
    assert (req.in_reply_to, req.references) == (None, None)


def test_new_mail_to_an_address_the_contact_no_longer_has_is_blocked(env: Env) -> None:
    _no_inbound(env)
    action_id = approved(env, ActionType.reply_draft, {**NEW_MAIL, "compose_to": OTHER})
    assert_blocked(env, action_id, "no longer the contact's")


def test_new_mail_can_be_redirected_by_the_owner(env: Env) -> None:
    _no_inbound(env)
    action_id = approved(env, ActionType.reply_draft, {**NEW_MAIL, "owner_to": OTHER})
    assert execute_action(env.deps, action_id, 1).status == "sent"
    assert [r.to for r in env.replies.replies] == [OTHER]


def test_new_mail_in_draft_mode_becomes_a_gmail_draft(env: Env) -> None:
    _no_inbound(env)
    set_company(env, outbound_mode=OutboundMode.draft)
    action_id = approved(env, ActionType.reply_draft, NEW_MAIL)
    assert execute_action(env.deps, action_id, 1).status == "sent"
    assert [(r.to, r.thread_id) for r in env.drafts.created] == [(TENANT_MAIL, "")]
    assert env.replies.replies == []


def test_a_typed_recipient_does_not_bypass_the_company_pause(env: Env) -> None:
    set_company(env, paused=True)
    assert_blocked(env, approved(env, ActionType.reply_draft, {**REPLY, "owner_to": OTHER}), "company paused")


def test_a_typed_to_is_ignored_on_whatsapp(env: Env) -> None:
    action_id = approved(env, ActionType.reply_draft, {**REPLY, "channel": "whatsapp", "owner_to": OTHER})
    assert execute_action(env.deps, action_id, 1).status == "sent"
    assert [m.payload["to"] for m in env.wa.sent] == [TENANT_NR[1:]]
    assert _target(env) == TENANT_NR


def test_a_shown_address_that_is_not_the_real_recipient_sends_nothing(env: Env) -> None:
    assert_blocked(
        env, approved(env, ActionType.reply_draft, {**REPLY, "shown_to": OTHER}), "address than the one shown"
    )
    assert send_count(env) == 0


def test_a_shown_address_that_matches_sends(env: Env) -> None:
    action_id = approved(env, ActionType.reply_draft, {**REPLY, "shown_to": TENANT_MAIL.upper()})
    assert execute_action(env.deps, action_id, 1).status == "sent"


def test_a_typed_to_keeps_the_case_contact_guards(env: Env) -> None:
    """A typed To replaces the address only: the thread is still the contact's own, or nothing is sent."""
    set_rows(env, ChannelIdentity, valid_to=datetime.now(UTC).date() - timedelta(days=1))
    action_id = approved(env, ActionType.reply_draft, {**REPLY, "owner_to": OTHER})
    assert_blocked(env, action_id, "no inbound message from the case contact")


def test_typing_your_own_address_with_copies_still_counts_against_the_cap(env: Env) -> None:
    env.deps = replace(env.deps, tenant_sends_per_hour=1)
    first = approved(env, ActionType.reply_draft, {**REPLY, "owner_to": OWNER_MAIL, "cc": [COPY]})
    assert execute_action(env.deps, first, 1).status == "sent"
    outcome = execute_action(env.deps, approved(env, ActionType.reply_draft, REPLY), 1)
    assert (outcome.status, "hourly tenant send cap" in (outcome.reason or "")) == ("blocked", True)
    assert len(env.replies.replies) == 1
