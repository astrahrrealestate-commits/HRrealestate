"""Which mail gets a draft on its own: what needs a reply, what is urgent, and what a person involved wrote."""

import pytest

from app.contracts import Category, Channel, Entities, SenderRole, Suspicious, Understanding, Urgency
from app.pipeline.draft_scope import wants_draft

PERSON = "sanne@example.test"


def _und(
    *,
    requires_reply: bool = False,
    urgency: Urgency = Urgency.low,
    role: SenderRole | None = None,
    category: Category = Category.maintenance,
    suspicious: bool = False,
) -> Understanding:
    return Understanding(
        category=category, intent="x", urgency=urgency, requires_reply=requires_reply, entities=Entities.none(),
        suspicious=Suspicious(flag=suspicious, reason="r" if suspicious else None), confidence=0.9, sender_role=role,
        needs_research=False, research_questions=[], prompt_version="understanding/v7",
    )  # fmt: skip


def test_mail_that_needs_a_reply_gets_a_draft() -> None:
    assert wants_draft(_und(requires_reply=True), PERSON, Channel.gmail)


@pytest.mark.parametrize("urgency", [Urgency.high, Urgency.emergency])
def test_urgent_mail_gets_a_draft(urgency: Urgency) -> None:
    assert wants_draft(_und(urgency=urgency), PERSON, Channel.gmail)


@pytest.mark.parametrize(
    "role", [SenderRole.tenant, SenderRole.contractor, SenderRole.legal, SenderRole.vve, SenderRole.prospect]
)
def test_mail_from_a_person_involved_gets_a_draft(role: SenderRole) -> None:
    assert wants_draft(_und(role=role), PERSON, Channel.gmail)


@pytest.mark.parametrize("role", [SenderRole.business, None])
def test_routine_business_and_unknown_mail_does_not(role: SenderRole | None) -> None:
    assert not wants_draft(_und(role=role), PERSON, Channel.gmail)


@pytest.mark.parametrize(
    "sender",
    ["no-reply@bank.test", "NoReply@x.test", "do-not-reply@x.test", "donotreply@x.test", "mailer-daemon@x.test",
     "notifications@x.test", "notifications-billing@x.test", "billing.no-reply@x.test",
     "geen-antwoord@x.test", "niet-beantwoorden@x.test", "bounce@x.test", "postmaster@x.test"],
)  # fmt: skip
def test_an_automated_address_is_never_drafted_to_even_when_triage_asks(sender: str) -> None:
    assert not wants_draft(_und(urgency=Urgency.high, role=SenderRole.contractor), sender, Channel.gmail)
    assert not wants_draft(_und(requires_reply=True), sender, Channel.gmail)


def test_spam_and_suspicious_mail_are_left_to_triage() -> None:
    assert not wants_draft(_und(urgency=Urgency.high, category=Category.spam), PERSON, Channel.gmail)
    assert not wants_draft(_und(urgency=Urgency.high, suspicious=True), PERSON, Channel.gmail)


def test_whatsapp_is_left_to_triage() -> None:
    urgent_tenant = _und(urgency=Urgency.high, role=SenderRole.tenant)
    assert not wants_draft(urgent_tenant, "+31600000000", Channel.whatsapp)
    assert wants_draft(_und(requires_reply=True), "+31600000000", Channel.whatsapp)
