"""Unit tests for GET /api/inbox/sent and X-EstateOS-Key ingestion metadata."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.api.inbox import sent
from app.api.v1.auth import Principal
from app.channels.gmail.mime import parse_email


def _principal() -> Principal:
    return Principal(
        company_id=uuid4(),
        owner_id=uuid4(),
        email="owner@estateos.nl",
    )


def _msg_row(
    *,
    provider_msg_id: str,
    subject: str,
    to: list[str],
    cc: list[str] | None = None,
    text: str = "Hello world",
    estateos_key: str | None = None,
    sent_at: datetime | None = None,
) -> SimpleNamespace:
    meta: dict[str, object] = {
        "subject": subject,
        "to": to,
        "cc": cc or [],
        "from": "owner@estateos.nl",
    }
    if estateos_key is not None:
        meta["estateos_key"] = estateos_key
    return SimpleNamespace(
        id=uuid4(),
        provider_msg_id=provider_msg_id,
        thread_ref=f"thr-{provider_msg_id}",
        sender_identity="owner@estateos.nl",
        text=text,
        meta=meta,
        sent_at=sent_at or datetime(2026, 12, 3, 10, 0, tzinfo=UTC),
    )


def _mock_session(rows: list[tuple[object, object, object, object]]) -> MagicMock:
    session = MagicMock()
    session.__enter__ = MagicMock(return_value=session)
    session.__exit__ = MagicMock(return_value=False)
    session.execute.return_value.all.return_value = rows
    return session


def test_list_sent_mail_tags_estateos_vs_gmail_and_filters() -> None:
    action_id = uuid4()
    case_id = uuid4()
    m1 = _msg_row(
        provider_msg_id="gm-1",
        subject="Plumber update",
        to=["anne@example.com"],
        cc=["ops@estateos.nl"],
        text="Plumber arrives at 10:00.",
    )
    m2 = _msg_row(
        provider_msg_id="gm-2",
        subject="Manual draft sent in Gmail",
        to=["bob@example.com"],
        estateos_key="key-123",
        text="Sent from Gmail after EstateOS drafted it.",
    )
    m3 = _msg_row(
        provider_msg_id="gm-3",
        subject="Direct Gmail outreach",
        to=["carol@example.com"],
        text="Written directly inside Gmail.",
    )
    rows = [
        (m1, uuid4(), action_id, case_id),
        (m2, None, None, None),
        (m3, None, None, None),
    ]

    with patch.object(sent, "Session", return_value=_mock_session(rows)):
        all_res = sent.list_sent_mail(engine=MagicMock(), principal=_principal())
        estateos_res = sent.list_sent_mail(engine=MagicMock(), principal=_principal(), source="estateos")
        gmail_res = sent.list_sent_mail(engine=MagicMock(), principal=_principal(), source="gmail")
        search_res = sent.list_sent_mail(engine=MagicMock(), principal=_principal(), q="plumber")

    assert all_res.counts.all == 3
    assert all_res.counts.estateos == 2
    assert all_res.counts.gmail == 1
    assert [it.source for it in all_res.items] == ["estateos", "estateos", "gmail"]
    assert all_res.items[0].action_id == str(action_id)
    assert all_res.items[0].case_id == str(case_id)
    assert all_res.items[0].cc == ["ops@estateos.nl"]
    assert all_res.model_dump(by_alias=True)["items"][0]["providerMsgId"] == "gm-1"

    assert [it.provider_msg_id for it in estateos_res.items] == ["gm-1", "gm-2"]
    assert [it.provider_msg_id for it in gmail_res.items] == ["gm-3"]
    assert [it.provider_msg_id for it in search_res.items] == ["gm-1"]
    assert search_res.counts.all == 1


def test_parse_email_extracts_estateos_key_header() -> None:
    raw = (
        b"From: owner@estateos.nl\r\n"
        b"To: tenant@example.com\r\n"
        b"Subject: Rent receipt\r\n"
        b"X-EstateOS-Key: est-key-42\r\n"
        b"\r\n"
        b"Thank you for your payment.\r\n"
    )
    parsed = parse_email(raw)
    assert parsed.estateos_key == "est-key-42"
