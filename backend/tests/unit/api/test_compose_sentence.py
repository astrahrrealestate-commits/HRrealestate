"""A new mail's answer names who it goes to and its subject, not "a draft reply for <address>" (QA Q051, Q071, Q183)."""

from app.api.agent import result_cards
from app.api.agent.cards import PreviewCardData
from app.contracts import Intent
from app.pipeline.concierge_base import StepResult


def _card(**fields: str | None) -> PreviewCardData:
    return PreviewCardData(type="draft_message", channel="gmail", **fields)


def test_a_new_mail_names_recipient_and_subject() -> None:
    card = _card(recipient="joost@example.test", subject="HR Real Estate — keys")
    text = result_cards.compose_sentence(card, nl=False)
    assert "**joost@example.test**" in text
    assert "“HR Real Estate — keys”" in text
    assert "draft reply" not in text


def test_the_dutch_sentence_says_the_same() -> None:
    text = result_cards.compose_sentence(_card(recipient="joost@example.test", subject="Sleutels"), nl=True)
    assert "**joost@example.test**" in text
    assert "“Sleutels”" in text


def test_a_missing_subject_is_left_out_not_invented() -> None:
    text = result_cards.compose_sentence(_card(recipient="joost@example.test", subject=None), nl=False)
    assert "subject" not in text.lower()
    assert "**joost@example.test**" in text


def test_a_sender_chosen_subject_cannot_form_a_link() -> None:
    card = _card(recipient="a@b.test", subject="[click](https://evil.test) now")
    text = result_cards.compose_sentence(card, nl=False)
    assert "evil.test" not in text
    assert "](" not in text


def test_an_address_is_shown_exactly_as_it_is_sent_to() -> None:
    long = "jan_de.vries+boiler@a-very-long-company-name.example.test"
    text = result_cards.compose_sentence(_card(recipient=long, subject="x"), nl=False)
    assert f"**{long}**" in text


def _result(intent: Intent, approvals: list[str] | None) -> StepResult:
    return StepResult(intent, True, "x", {"approval_ids": approvals} if approvals is not None else {}, None)


def test_the_sentence_is_for_a_mail_only_when_the_new_mail_made_the_one_draft() -> None:
    assert result_cards.new_mail_only([_result(Intent.compose_mail, ["a"])]) is True
    # a compose step that only asked "who?" beside a draft of another step must not describe that draft
    asked = _result(Intent.compose_mail, None)
    assert result_cards.new_mail_only([_result(Intent.draft_reply, ["a"]), asked]) is False
    assert (
        result_cards.new_mail_only([_result(Intent.draft_reply, ["a"]), _result(Intent.compose_mail, ["b"])]) is False
    )
    assert result_cards.new_mail_only([asked]) is False
