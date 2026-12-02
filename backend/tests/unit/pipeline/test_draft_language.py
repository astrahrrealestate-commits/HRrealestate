"""Unit tests for Bug 25 (reply language detection) and Bug 26 (sign-off language alignment)."""

from app.pipeline.draft_language import (
    any_language_mismatch,
    detect_thread_reply_language,
    language_mismatch,
    normalize_signoff_language,
)


def test_english_body_replaces_dutch_signoff_with_best_regards() -> None:
    raw = (
        "Dear Sai,\n\n"
        "Thank you for your message regarding the rent invoice for your apartment.\n"
        "We will verify the payment tomorrow and confirm once received.\n\n"
        "Met vriendelijke groet,\n"
        "Harjot Singh"
    )
    cleaned = normalize_signoff_language(raw, target_lang="en")
    assert "Met vriendelijke groet" not in cleaned
    assert "Best regards,\nHarjot Singh" in cleaned


def test_dutch_body_replaces_english_signoff_with_met_vriendelijke_groet() -> None:
    raw = (
        "Beste Jan,\n\n"
        "Bedankt voor uw bericht over de lekkage in de keuken. "
        "De loodgieter komt morgen langs om het probleem op te lossen.\n\n"
        "Best regards,\n"
        "Harjot Singh"
    )
    cleaned = normalize_signoff_language(raw, target_lang="nl")
    assert "Best regards" not in cleaned
    assert "Met vriendelijke groet,\nHarjot Singh" in cleaned


def test_language_mismatch_flags_opposite_language_drafts() -> None:
    dutch = "Beste tenant, we hebben de factuur ontvangen en sturen morgen een overzicht van de huur."
    english = "Dear tenant, we have received your invoice and will review the deposit tomorrow."
    assert language_mismatch(dutch, "en") is True
    assert language_mismatch(english, "nl") is True
    assert language_mismatch(english, "en") is False
    assert language_mismatch(dutch, "nl") is False
    assert any_language_mismatch([english, dutch], "en") is True


def test_detect_thread_reply_language_falls_back_when_first_text_ambiguous() -> None:
    assert detect_thread_reply_language("OK", "Please find attached the signed tenancy contract.") == "en"
    assert detect_thread_reply_language(None, "Zie bijlage voor de nieuwe huurovereenkomst.") == "nl"
