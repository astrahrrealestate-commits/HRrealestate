"""Unit tests for deterministic draft checks shown on inbox draft cards."""

from app.pipeline.draft_checks import evaluate_draft_checks


def test_all_five_checks_pass_for_grounded_dutch_draft() -> None:
    text = (
        "Beste mevrouw Jansen,\n\n"
        "Dank voor uw bericht en de foto. Wij schakelen vandaag een loodgieter in voor het plafond.\n\n"
        "Met vriendelijke groet,\nHarjot Singh"
    )
    checks = evaluate_draft_checks(
        text,
        source_text="Er komt water door het plafond in de badkamer.",
        expected_lang="nl",
        commitments=[],
        recipient_label="A. Jansen",
    )
    assert len(checks) == 5
    assert all(c["passed"] for c in checks)


def test_checks_flag_unverified_link_and_language_mismatch() -> None:
    text = (
        "Dear Mrs Jansen,\n\n"
        "Please pay via https://evil.example/pay now and we have attached the invoice.\n\n"
        "Best regards,\nHarjot"
    )
    checks = evaluate_draft_checks(
        text,
        source_text="Er zit een vochtplek op het plafond.",
        expected_lang="nl",
        commitments=["Plumber visit scheduled"],
        recipient_label="A. Jansen",
    )
    by_id = {c["id"]: c for c in checks}
    assert by_id["entities"]["passed"] is False
    assert by_id["claims"]["passed"] is False
    assert by_id["language"]["passed"] is False
    assert "1 commitment(s)" in by_id["recipient"]["detail"]
