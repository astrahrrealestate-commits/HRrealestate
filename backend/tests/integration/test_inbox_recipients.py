"""The send dialog's To/Cc/Bcc (ADR 0022) and the honest delivery state behind its "Sent"."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, delete
from sqlalchemy.orm import Session

from app.api.v1.auth import require_session
from app.api.v1.sections import Access
from app.channels.dashboard import feed
from app.contracts import ActionType, Category, Channel, OwnerMessage, Urgency
from app.db.enums import ActionStatus, FeedKind, SendStatus
from app.db.models import ActionRow, Case, Company, Send
from app.pipeline import approvals
from tests.integration.test_inbox_maintenance_approve import World, _world

pytestmark = pytest.mark.integration
OTHER, COPY = "nieuw@example.test", "kopie@example.test"


@pytest.fixture
def world(migrated_engine: Engine, pg_url: str) -> Iterator[World]:
    yield from _world(migrated_engine, pg_url, suspicious=False)


def _payload(w: World) -> dict[str, Any]:
    with Session(w.engine) as s:
        return dict(s.get_one(ActionRow, w.action).payload)


def _decide(w: World, **body: Any) -> Any:
    return w.client.post(f"/api/inbox/approvals/{w.approval}/decide", json={"choice": "d1", **body})


def test_a_repeat_click_never_changes_who_an_approved_draft_goes_to(world: World) -> None:
    r = _decide(world, to=f"Nieuw <{OTHER.upper()}>", cc=[f"{COPY}, {COPY}"])
    assert r.status_code == 200
    assert (r.json()["actionId"], r.json()["draftVersion"]) == (str(world.action), 1)
    stored = _payload(world)
    assert (stored["owner_to"].lower(), stored["cc"]) == (OTHER, [COPY])
    assert _decide(world).status_code == 200  # approved but not sent yet: the click re-queues
    assert _payload(world) == stored
    assert _decide(world, to=COPY).status_code == 409
    assert world.client.post(f"/api/inbox/approvals/{world.approval}/decide", json={"choice": "reject"}).is_success
    assert _payload(world) == stored


def test_the_shown_address_is_stored_for_the_sender_to_check(world: World) -> None:
    assert _decide(world, shown_to=OTHER).status_code == 200
    assert _payload(world)["shown_to"] == OTHER


@pytest.mark.parametrize("bad", ["jan@bedrijf..nl", "jan.@bedrijf.nl", "jan@-bedrijf.nl"])
def test_an_address_the_sender_would_refuse_is_refused_before_approving(world: World, bad: str) -> None:
    assert _decide(world, to=bad).status_code == 422
    assert world.wf.calls == []


def _reply(w: World, **body: Any) -> Any:
    return w.client.post(f"/api/inbox/threads/{w.case}/reply", json={"body": "Hallo", "channel": "gmail", **body})


def test_a_typed_reply_carries_its_recipients(world: World) -> None:
    r = _reply(world, to=OTHER, cc=[COPY], bcc=[COPY])
    assert r.status_code == 200
    with Session(world.engine) as s:
        payload = s.get_one(ActionRow, UUID(r.json()["actionId"])).payload
    assert (payload["owner_to"], payload["cc"], payload["bcc"]) == (OTHER, [COPY], [COPY])


def test_a_typed_whatsapp_reply_refuses_recipients(world: World) -> None:
    assert _reply(world, channel="whatsapp", cc=[COPY]).status_code == 422
    assert world.wf.calls == []


def test_an_edited_draft_keeps_the_recipients_of_this_click(world: World) -> None:
    assert _decide(world, edited_text="C", to=OTHER).status_code == 200
    assert (_payload(world)["owner_to"], _payload(world)["body_variants"][0]) == (OTHER, "C")


def test_a_new_draft_version_starts_without_the_old_recipients(world: World) -> None:
    with Session(world.engine) as s, s.begin():
        action = s.get_one(ActionRow, world.action)
        action.payload = {**action.payload, "owner_to": OTHER, "cc": [COPY], "compose": True}
        approvals.revise(s, world.company, action, ["Nieuw"], editor="owner", urgency=Urgency.normal,
                         now=datetime.now(UTC))  # fmt: skip
    assert not {"owner_to", "cc", "bcc"} & _payload(world).keys()
    assert _payload(world)["compose"] is True


@pytest.mark.parametrize("body", [{"to": "geen adres"}, {"to": f"{OTHER}, {COPY}"}, {"cc": ["x@@y"]}])
def test_a_bad_address_is_refused_and_nothing_is_approved(world: World, body: dict[str, Any]) -> None:
    assert _decide(world, **body).status_code == 422
    assert world.wf.calls == []


def test_a_typed_to_on_a_whatsapp_draft_is_refused(world: World) -> None:
    with Session(world.engine) as s, s.begin():
        action = s.get_one(ActionRow, world.action)
        action.payload = {**action.payload, "channel": "whatsapp"}
    assert _decide(world, to=OTHER).status_code == 422
    assert world.wf.calls == []


def _delivery(w: World) -> dict[str, Any]:
    r = w.client.get(f"/api/inbox/actions/{w.action}/delivery", params={"version": 1})
    assert r.status_code == 200
    return dict(r.json())


def test_delivery_is_queued_until_the_sender_records_something(world: World) -> None:
    assert _decide(world).status_code == 200
    assert _delivery(world) == {"state": "queued", "reason": None, "target": None}


@pytest.mark.parametrize(
    ("status", "error", "state"),
    [(SendStatus.sent, None, "sent"), (SendStatus.failed, "rejected", "failed"), (SendStatus.pending, None, "queued")],
)
def test_delivery_follows_the_send_row(world: World, status: SendStatus, error: str | None, state: str) -> None:
    with Session(world.engine) as s, s.begin():
        s.add(Send(company_id=world.company, action_id=world.action, idempotency_key=f"exec:{world.action}:1",
                   channel=Channel.gmail, target=OTHER, status=status, error=error))  # fmt: skip
    assert _delivery(world) == {"state": state, "reason": error, "target": OTHER}


def test_delivery_reports_why_the_sender_blocked(world: World) -> None:
    with Session(world.engine) as s, s.begin():
        feed.deliver(s, world.company, f"blocked:exec:{world.action}:1", FeedKind.alert, None,
                     OwnerMessage(text="Reply not sent to the tenant: case has no contact person."))  # fmt: skip
    body = _delivery(world)
    assert body["state"] == "blocked"
    assert "no contact person" in body["reason"]


def test_delivery_of_an_unknown_action_is_404(world: World) -> None:
    assert world.client.get(f"/api/inbox/actions/{uuid4()}/delivery").status_code == 404


def test_a_copy_ready_text_in_the_owners_feed_is_not_reported_as_sent(world: World) -> None:
    with Session(world.engine) as s, s.begin():
        s.add(Send(company_id=world.company, action_id=world.action, idempotency_key=f"exec:{world.action}:1",
                   channel=Channel.dashboard, target=f"owner:{uuid4()}", status=SendStatus.sent))  # fmt: skip
    assert _delivery(world) == {"state": "to_owner", "reason": None, "target": None}


def test_another_companys_delivery_is_404(world: World) -> None:
    with Session(world.engine) as s, s.begin():
        company = Company(name="Other")
        s.add(company)
        s.flush()
        case = Case(company_id=company.id, category=Category.maintenance, urgency=Urgency.high, summary="x")
        s.add(case)
        s.flush()
        action = ActionRow(company_id=company.id, case_id=case.id, type=ActionType.reply_draft, payload={},
                           rationale="r", context_ref=[], status=ActionStatus.approved)  # fmt: skip
        s.add(action)
        s.flush()
        ids = company.id, case.id, action.id
    try:
        assert world.client.get(f"/api/inbox/actions/{ids[2]}/delivery").status_code == 404
    finally:
        with Session(world.engine) as s, s.begin():
            for model, row_id in ((ActionRow, ids[2]), (Case, ids[1]), (Company, ids[0])):
                s.execute(delete(model).where(model.id == row_id))


def test_a_dashboard_only_profile_cannot_read_where_a_mail_went(world: World) -> None:
    owner = world.client.app.dependency_overrides[require_session]()  # type: ignore[attr-defined]
    reader = replace(owner, access=Access(role="member", sections=frozenset({"dashboard"})))
    world.client.app.dependency_overrides[require_session] = lambda: reader  # type: ignore[attr-defined]
    assert world.client.get(f"/api/inbox/actions/{world.action}/delivery").status_code == 403


def test_send_live_belongs_to_the_click_not_to_a_later_draft_version(world: World) -> None:
    assert _decide(world, edited_text="C", send_mode="send").status_code == 200
    assert _payload(world)["send_mode"] == "send"
    with Session(world.engine) as s, s.begin():
        action = s.get_one(ActionRow, world.action)
        approvals.revise(s, world.company, action, ["Nieuw"], editor="owner", urgency=Urgency.normal,
                         now=datetime.now(UTC))  # fmt: skip
    assert "send_mode" not in _payload(world)


def test_an_oversized_cc_entry_is_refused(world: World) -> None:
    assert _decide(world, cc=["a@example.test," * 200]).status_code == 422
