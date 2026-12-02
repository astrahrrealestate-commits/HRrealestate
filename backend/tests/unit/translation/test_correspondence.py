"""Unit tests for business translation salutation normalization (Bug 31)."""

from app.translation.correspondence import normalize_business_translation


def test_dear_sai_never_renders_as_lieve_sai() -> None:
    src = "Dear Sai,\n\nPlease transfer the service charges by Friday.\n\nBest regards,\nHarjot"
    translated = "Lieve Sai,\n\nGelieve de servicekosten voor vrijdag over te maken.\n\nMet vriendelijke groet,\nHarjot"
    out = normalize_business_translation(translated, target="nl", source_text=src)
    assert out.startswith("Beste Sai,")
    assert "Lieve Sai" not in out


def test_dear_sir_madam_maps_to_geachte_heer_mevrouw() -> None:
    src = "Dear Sir/Madam,\n\nRegarding the VvE invoice."
    translated = "Lieve heer/mevrouw,\n\nBetreffende de VvE-factuur."
    out = normalize_business_translation(translated, target="nl", source_text=src)
    assert out.startswith("Geachte heer/mevrouw,")


def test_en_target_is_untouched() -> None:
    text = "Lieve Sai,\nDit blijft zo."
    assert normalize_business_translation(text, target="en") == text
