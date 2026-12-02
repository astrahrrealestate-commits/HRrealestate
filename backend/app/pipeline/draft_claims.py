"""Claims a draft may not make (QA 2026-12-01, items 1 and 2): it never says something happened that nothing did.

Three kinds, found per sentence in Dutch and English:
- `attachment`: our reply carries no files, so "in de bijlagen vindt u ..." is always false. Pointing at the files the
  sender attached ("op de bijgevoegde factuur", "in de bijlage van uw mail") is fine.
- `payment`: nothing here sees the bank (Exact Online is not synced), so "we received/verified your payment" is allowed
  only when the BRIXX ledger line in the source says the latest invoice is paid. A tenant writing "paid" proves nothing.
- `details`: no reply changes an address, account or contact detail, so "your address has been updated" is never true.
Questions and negated sentences ("nog niet ontvangen", "cannot confirm") are not claims. Pure: text in, kinds out.
"""

import re
from collections.abc import Sequence

ATTACHMENT, PAYMENT, DETAILS = "attachment", "payment", "details"

_FLAGS = re.IGNORECASE
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_NEGATED = re.compile(r"\b(niet|geen|nooit|zonder|not|no|never|without)\b|n't\b", _FLAGS)
_PAID_LINE = re.compile(r"rent invoiced for \d{4}-\d{2}: .*\(paid\)", _FLAGS)

_ATTACHMENT = re.compile(
    r"\bin (?:de )?bijlagen?\b(?!\s+(?:van|bij)\s+(?:uw|je|jouw|de afzender))"
    r"|\b(?:bijgevoegd|bijgesloten|bijgaand)\b(?=.{0,25}\b(?:treft|vindt|ontvangt|ziet|zie)\b)"
    r"|\b(?:treft|vindt|ontvangt)\s+u\b.{0,60}\b(?:bijgevoegd|bijgesloten|bijlagen?)\b"
    r"|\bals bijlage\b"
    r"|\b(?:please find|please see (?:the )?attached|find (?:it |them )?(?:attached|enclosed))\b"
    r"|\b(?:i|we)(?: have|'ve)? attached\b"
    r"|\b(?:attached|enclosed) (?:you will find|is|are)\b",
    _FLAGS,
)
_MONEY = r"(?:betaling|overboeking|overschrijving|betaalbewijs|huur|factuur|bedrag|termijn)"
_RECEIVED = r"(?:ontvangen|bijgeschreven|verwerkt|voldaan|geverifieerd|gecontroleerd|binnengekomen|bevestigd)"
_PAYMENT = re.compile(
    rf"\b{_MONEY}\b.{{0,60}}\b(?:is|zijn|werd|werden)\b.{{0,25}}\b{_RECEIVED}\b"
    rf"|\b(?:we|wij|ik)\s+(?:hebben|heb)\b.{{0,50}}\b{_MONEY}\b.{{0,40}}\b{_RECEIVED}\b"
    r"|\b(?:bevestig|bevestigen)\b.{0,40}\b(?:ontvangst|betaling)\b"
    r"|\b(?:we|i)\s+(?:have\s+|'ve\s+)?(?:received|verified|confirmed|processed|checked)\b.{0,30}\bpayment\b"
    r"|\bpayment\b.{0,40}\b(?:has been|have been|was|is)\b.{0,15}\b(?:received|verified|confirmed|processed|settled)\b",
    _FLAGS,
)
_THING = (
    r"(?:adres|factuuradres|factureringsadres|postadres|rekeningnummer|bankgegevens|bankrekening|iban|gegevens|"
    r"contactgegevens|telefoonnummer|e-?mailadres)"
)
_CHANGED = r"(?:aangepast|gewijzigd|bijgewerkt|geüpdatet|veranderd|doorgevoerd|vastgelegd|verwerkt|gecorrigeerd)"
_DETAILS = re.compile(
    rf"\b{_THING}\b.{{0,40}}\b(?:is|zijn|werd|werden)\b.{{0,20}}\b{_CHANGED}\b"
    rf"|\b(?:we|wij|ik)\s+(?:hebben|heb)\b.{{0,50}}\b{_THING}\b.{{0,40}}\b{_CHANGED}\b"
    r"|\b(?:address|details|account)\b.{0,30}\b(?:has|have) been\b.{0,10}\b(?:updated|changed|corrected)\b"
    r"|\b(?:we|i)(?: have|'ve)?\s+(?:updated|changed|corrected)\b.{0,30}\b(?:address|details)\b",
    _FLAGS,
)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(text) if s.strip()]


def _states(sentence: str) -> bool:
    """A statement of fact: not a question and not negated."""
    return not sentence.endswith("?") and not _NEGATED.search(sentence)


def claim_kinds(text: str, ledger: str) -> list[str]:
    """The kinds of unsupported claim in `text`. `ledger` is the BRIXX tenancy text only: tenant or thread text must
    never vouch for a payment, or a tenant could write the "(paid)" line himself."""
    found: set[str] = set()
    paid = bool(_PAID_LINE.search(ledger))
    for sentence in _sentences(text):
        if _ATTACHMENT.search(sentence):
            found.add(ATTACHMENT)
        if not _states(sentence):
            continue
        if not paid and _PAYMENT.search(sentence):
            found.add(PAYMENT)
        if _DETAILS.search(sentence):
            found.add(DETAILS)
    return sorted(found)


def clean_variants(variants: Sequence[str], ledger: str) -> tuple[list[str], list[str]]:
    """The variants without an unsupported claim, and the kinds of claim in the ones dropped."""
    kept: list[str] = []
    dropped: set[str] = set()
    for variant in variants:
        kinds = claim_kinds(variant, ledger)
        if kinds:
            dropped.update(kinds)
        else:
            kept.append(variant)
    return kept, sorted(dropped)
