"""The inbox search answer lists tenant mail: links, addresses and account numbers in it are never shown."""

from app.pipeline.concierge_reads import _format_thread_summary


def _row(sender: str, snippet: str) -> dict[str, str]:
    return {"thread_key": "t1", "sender": sender, "sent_at": "2026-12-01T10:00:00", "snippet": snippet}


def test_a_link_or_address_in_a_mail_or_display_name_is_not_shown() -> None:
    text = _format_thread_summary(
        "message(s)", [_row("Pay at https://evil.example/pay", "Mail evil@attacker.test or www.evil.example")]
    )
    assert "evil" not in text
    assert "(/inbox?thread=t1)" in text


def test_the_senders_own_address_stays_readable() -> None:
    text = _format_thread_summary("message(s)", [_row("sanne@example.test", "Lekkage in de badkamer")])
    assert "sanne@example.test" in text
    assert "Lekkage in de badkamer" in text
