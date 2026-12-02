"""Unit tests for Reply All recipient deduplication and owner Cc/Bcc extraction."""

from app.context.message_origin import reply_all_cc
from app.pipeline.concierge_proposals import _extract_owner_email, _owner_copy_instructions


def test_reply_all_cc_excludes_primary_own_and_duplicates() -> None:
    found = reply_all_cc(
        ["owner@hrrealestate.nl", "owner+tag@hrrealestate.nl", "partner@bank.nl"],
        ["notary@office.nl", "PARTNER@bank.nl", "tenant@example.nl"],
        primary_to="tenant@example.nl",
        own_addresses=["owner@hrrealestate.nl"],
    )
    assert found == ["partner@bank.nl", "notary@office.nl"]


def test_owner_copy_instructions_extracts_cc_bcc_and_preserves_primary_to() -> None:
    cc, bcc, reply_all, stripped = _owner_copy_instructions(
        "Email mohan@example.com cc sarah@example.com, legal@office.nl bcc audit@hr.nl about rent invoice"
    )
    assert cc == ["sarah@example.com", "legal@office.nl"]
    assert bcc == ["audit@hr.nl"]
    assert reply_all is False
    assert _extract_owner_email(stripped) == "mohan@example.com"


def test_owner_copy_instructions_detects_reply_all() -> None:
    cc, bcc, reply_all, _ = _owner_copy_instructions("Please reply all to this email and confirm Friday")
    assert cc == []
    assert bcc == []
    assert reply_all is True
