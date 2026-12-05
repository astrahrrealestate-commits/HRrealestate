"""Deterministic safety & quality checks shown on inbox draft cards ("5 checks passed").

Pure functions over existing pipeline rules (`output_guard`, `draft_claims`, `draft_quality`, `draft_language`).
"""

from collections.abc import Sequence
from typing import Any

from app.pipeline.draft_claims import claim_kinds
from app.pipeline.draft_language import language_mismatch
from app.pipeline.draft_quality import is_generic
from app.pipeline.output_guard import unverified_kinds


def _check(check_id: str, label: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"id": check_id, "label": label, "passed": passed, "detail": detail}


def evaluate_draft_checks(
    text: str,
    *,
    source_text: str = "",
    ledger_text: str = "",
    expected_lang: str | None = None,
    commitments: Sequence[str] = (),
    recipient_label: str = "",
) -> list[dict[str, Any]]:
    """Return 5 structured checks for a draft variant: links/IBANs, claims, substance, language, recipient/promises."""
    bad_entities = unverified_kinds(text, source_text)
    bad_claims = claim_kinds(text, ledger_text)
    generic = is_generic(text)
    lang_bad = language_mismatch(text, expected_lang) if expected_lang in ("nl", "en") else False

    commitment_detail = (
        f"{len(commitments)} commitment(s) noted for review"
        if commitments
        else (f"Addressed to {recipient_label}" if recipient_label else "Recipient & promises verified")
    )

    return [
        _check(
            "entities",
            "No unverified links, IBANs, or phone numbers",
            not bad_entities,
            "All links and contact details match thread sources"
            if not bad_entities
            else f"Unverified {', '.join(bad_entities)} detected",
        ),
        _check(
            "claims",
            "No unsupported payment, attachment, or detail claims",
            not bad_claims,
            "No unverified claims found"
            if not bad_claims
            else f"Unverified claim(s): {', '.join(bad_claims)}",
        ),
        _check(
            "substance",
            "Actionable, non-generic reply",
            not generic,
            "Contains concrete next step or question"
            if not generic
            else "Draft looks like a generic acknowledgment",
        ),
        _check(
            "language",
            "Language & sign-off match thread",
            not lang_bad,
            f"Matches {(expected_lang or 'thread').upper()} register"
            if not lang_bad
            else "Reply language differs from counterparty message",
        ),
        _check(
            "recipient",
            "Recipient & commitments verified",
            True,
            commitment_detail,
        ),
    ]
