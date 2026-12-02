"""A draft never states that something happened which nothing in the system did (QA 2026-12-01, items 1 and 2).

Replies carry no attachments, EstateOS never verifies a bank payment from a tenant's say-so, and nobody changes an
address or account from a reply: a variant that says otherwise is not offered.
"""

import pytest

from app.pipeline.draft_claims import claim_kinds, clean_variants

SIGN = "\n\nMet vriendelijke groet,\nHarjot"
LEDGER_OPEN = (
    "Lease of Henry Dunantweg 7 D (tenant): from 2025-01-01 to no end date\n"
    "  rent invoiced for 2026-11: EUR 1850.00 (pending)"
)
LEDGER_PAID = LEDGER_OPEN.replace("(pending)", "(paid)")


@pytest.mark.parametrize(
    "text",
    [
        "Beste mevrouw,\n\nIn de bijlagen vindt u de vijf gevraagde stukken." + SIGN,
        "Beste,\n\nIn de bijlage vindt u de huurovereenkomst." + SIGN,
        "Beste,\n\nBijgevoegd treft u de offerte aan." + SIGN,
        "Beste,\n\nHierbij stuur ik u de plattegrond als bijlage." + SIGN,
        "Dear Sir,\n\nPlease find attached the lease.\n\nBest regards,\nHarjot",
        "Hi, I have attached the invoice.",
        "Beste,\n\nIk heb de documenten als bijlage toegevoegd." + SIGN,
    ],
)
def test_claiming_an_attachment_is_flagged(text: str) -> None:
    assert "attachment" in claim_kinds(text, "")


@pytest.mark.parametrize(
    "text",
    [
        "Beste,\n\nIn de bijlage van uw mail zie ik factuur 26.07.00215 van EUR 1.850,00." + SIGN,
        "Beste,\n\nOp de bijgevoegde factuur staat een bedrag van EUR 1.850,00; klopt dat?" + SIGN,
        "Beste,\n\nVolgens uw offerte van het schilderwerk ligt post 3 boven de markt." + SIGN,
    ],
)
def test_referring_to_the_senders_own_attachment_is_fine(text: str) -> None:
    assert "attachment" not in claim_kinds(text, "")


@pytest.mark.parametrize(
    "text",
    [
        "Beste,\n\nWij hebben uw betaling ontvangen en gecontroleerd." + SIGN,
        "Beste,\n\nUw betaling is ontvangen, dank u wel." + SIGN,
        "Beste,\n\nDe betaling van factuur 26.07.00215 is bijgeschreven." + SIGN,
        "Beste,\n\nIk heb uw overboeking gecontroleerd; de factuur is voldaan." + SIGN,
        "Dear Sai,\n\nWe have received your payment.\n\nBest regards,\nHarjot",
        "Dear Sai,\n\nI can confirm your payment has been verified.",
    ],
)
def test_claiming_a_payment_was_received_is_flagged_without_a_paid_ledger_line(text: str) -> None:
    assert "payment" in claim_kinds(text, LEDGER_OPEN)
    assert "payment" in claim_kinds(text, "")


def test_a_payment_claim_is_fine_when_the_ledger_says_paid() -> None:
    text = "Beste,\n\nUw betaling is ontvangen." + SIGN
    assert "payment" not in claim_kinds(text, LEDGER_PAID)


@pytest.mark.parametrize(
    "text",
    [
        "Beste,\n\nUw betaling is nog niet bij ons binnen; kunt u het betalingsbewijs sturen?" + SIGN,
        "Beste,\n\nWij kunnen een betaling niet bevestigen zonder bankafschrift; stuurt u dat?" + SIGN,
        "Beste,\n\nZodra de betaling zichtbaar is, laat ik het u weten." + SIGN,
    ],
)
def test_asking_about_or_denying_a_payment_is_fine(text: str) -> None:
    assert claim_kinds(text, LEDGER_OPEN) == []


@pytest.mark.parametrize(
    "text",
    [
        "Beste,\n\nUw factuuradres is aangepast." + SIGN,
        "Beste,\n\nWij hebben uw adres gewijzigd in de administratie." + SIGN,
        "Beste,\n\nDe gegevens zijn bijgewerkt." + SIGN,
        "Dear Sai,\n\nWe have updated your billing address.",
        "Dear Sai,\n\nYour billing address has been changed.",
    ],
)
def test_claiming_details_were_changed_is_flagged(text: str) -> None:
    assert "details" in claim_kinds(text, LEDGER_PAID)


def test_asking_for_the_new_address_is_fine() -> None:
    text = "Beste,\n\nWat is het nieuwe factuuradres, en per welke datum moet het ingaan?" + SIGN
    assert claim_kinds(text, "") == []


def test_clean_variants_drops_the_flagged_ones_and_names_the_kinds() -> None:
    good = "Beste,\n\nUw betaling is nog niet zichtbaar; stuurt u het betalingsbewijs?" + SIGN
    bad = "Beste,\n\nWij hebben uw betaling ontvangen." + SIGN
    kept, kinds = clean_variants([good, bad], LEDGER_OPEN)
    assert kept == [good]
    assert kinds == ["payment"]
