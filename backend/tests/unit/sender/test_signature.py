"""Unit tests for deterministic email signature appending and deduplication."""

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.contracts import ActionType
from app.sender.gmail_reply import gmail_draft
from app.sender.signature import append_signature
from app.sender.tenant_plans import tenant_gmail


def test_append_signature_deduplicates_matching_trailing_name() -> None:
    body = "Beste mevrouw Jansen,\n\nWij sturen vandaag een loodgieter.\n\nMet vriendelijke groet,\nHarjot Singh"
    out = append_signature(body, "Harjot Singh\n+31 6 1234 5678")
    assert out == (
        "Beste mevrouw Jansen,\n\nWij sturen vandaag een loodgieter.\n\n"
        "Met vriendelijke groet,\nHarjot Singh\n+31 6 1234 5678"
    )


def test_append_signature_uses_single_newline_after_signoff_line() -> None:
    body = "Beste mevrouw Jansen,\n\nAkkoord.\n\nMet vriendelijke groet,"
    out = append_signature(body, "Harjot Singh\n+31 6 1234 5678")
    assert out == "Beste mevrouw Jansen,\n\nAkkoord.\n\nMet vriendelijke groet,\nHarjot Singh\n+31 6 1234 5678"


def test_append_signature_places_signature_above_forwarded_block() -> None:
    body = (
        "Kun je hiernaar kijken?\n\n"
        "---------- Forwarded message ---------\n"
        "From: A. Jansen <a.jansen@gmail.com>\n\n"
        "Lekkage in badkamer."
    )
    out = append_signature(body, "Harjot Singh\n+31 6 1234 5678")
    assert out.startswith("Kun je hiernaar kijken?\n\nHarjot Singh\n+31 6 1234 5678\n\n---------- Forwarded message")


def test_append_signature_ignores_blank_or_duplicate_signature() -> None:
    body = "Akkoord."
    assert append_signature(body, None) == "Akkoord."
    assert append_signature(body, "   \n  ") == "Akkoord."
    signed = append_signature(body, "Harjot Singh\n+31 6 1234 5678")
    assert append_signature(signed, "Harjot Singh\n+31 6 1234 5678") == signed


def test_gmail_draft_and_tenant_gmail_append_payload_signature(monkeypatch: pytest.MonkeyPatch) -> None:
    act = SimpleNamespace(
        id=uuid4(),
        company_id=uuid4(),
        case_id=uuid4(),
        type=ActionType.reply_draft,
        payload={
            "channel": "gmail",
            "forward": True,
            "owner_to": "plumber@example.nl",
            "subject": "Fwd: Lekkage",
            "signature": "Harjot Singh\n+31 6 1234 5678",
            "send_mode": "send",
        },
    )
    monkeypatch.setattr("app.sender.gmail_reply.latest_inbound", lambda *_a, **_kw: None)
    monkeypatch.setattr("app.sender.tenant_plans.latest_inbound", lambda *_a, **_kw: None)
    session = MagicMock()
    session.scalar.return_value = "beheer@hrrealestate.nl"

    draft_plan = gmail_draft(session, act, "Graag oppakken.", "k-1")  # type: ignore[arg-type]
    assert draft_plan.draft is not None
    assert draft_plan.draft.body == "Graag oppakken.\n\nHarjot Singh\n+31 6 1234 5678"

    send_plan = tenant_gmail(session, act, "Graag oppakken.", "k-2")  # type: ignore[arg-type]
    assert send_plan.draft is not None
    assert send_plan.draft.body == "Graag oppakken.\n\nHarjot Singh\n+31 6 1234 5678"
