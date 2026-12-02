"""Reply-language verification and deterministic sign-off alignment (Bugs 25 & 26)."""

import re
from collections.abc import Iterable, Sequence
from typing import Literal

from app.core.language import detect_language, language_scores

TargetLang = Literal["en", "nl"]

_NL_SIGNOFF_RE = re.compile(
    r"^((?:met\s+)?vriendelijke\s+groet(?:en)?|hartelijke\s+groet(?:en)?|hoogachtend)(\b.*)$",
    re.IGNORECASE,
)
_EN_SIGNOFF_RE = re.compile(
    r"^((?:best|kind|warm)\s+regards?|regards|yours\s+(?:sincerely|faithfully)|sincerely)(\b.*)$",
    re.IGNORECASE,
)
_GREETING_PREFIX_RE = re.compile(r"^(?:geachte|beste|hallo|hoi|dag|dear|hello|hi)\b", re.IGNORECASE)

LANGUAGE_MISMATCH_FEEDBACK = (
    "Language mismatch: your previous draft did not match the counterparty's language. "
    "Rewrite EVERY variant (greeting, body, and sign-off) completely in {lang_name}."
)


def detect_thread_reply_language(*texts: str | None) -> TargetLang | None:
    """Determine `'en'` or `'nl'` from the inbound message first, then fallback snippets."""
    for chunk in texts:
        if not chunk or not chunk.strip():
            continue
        lang = detect_language(chunk)
        if lang in ("en", "nl"):
            return lang
    return None


def _strip_trailing_signoff(lines: list[str]) -> str:
    """Body lines excluding trailing sign-off / signature block so a wrong sign-off never sways body detection."""
    end = len(lines)
    start = max(0, end - 4)
    cut = end
    for idx in range(start, end):
        stripped = lines[idx].strip()
        if _NL_SIGNOFF_RE.match(stripped) or _EN_SIGNOFF_RE.match(stripped):
            cut = idx
            break
    return "\n".join(lines[:cut])


def normalize_signoff_language(text: str, *, target_lang: str | None = None) -> str:
    """Ensure a reply's sign-off matches the language of the reply body (no Dutch sign-off on English drafts)."""
    if not text or not text.strip():
        return text
    lines = text.splitlines()
    body_text = _strip_trailing_signoff(lines)
    detected = detect_language(body_text)
    lang: str | None = detected if detected in ("en", "nl") else (target_lang if target_lang in ("en", "nl") else None)
    if lang is None:
        return text

    start = max(0, len(lines) - 4)
    changed = False
    for idx in range(start, len(lines)):
        raw = lines[idx]
        leading = raw[: len(raw) - len(raw.lstrip())]
        stripped = raw.strip()
        if lang == "en":
            m = _NL_SIGNOFF_RE.match(stripped)
            if m:
                lines[idx] = f"{leading}Best regards{m.group(2)}"
                changed = True
        else:
            m = _EN_SIGNOFF_RE.match(stripped)
            if m:
                lines[idx] = f"{leading}Met vriendelijke groet{m.group(2)}"
                changed = True
    return "\n".join(lines) if changed else text


def language_mismatch(text: str, target_lang: str | None) -> bool:
    """True when `text` is clearly written in the opposite language from `target_lang`."""
    if target_lang not in ("en", "nl") or not text.strip():
        return False
    lines = [ln for ln in text.splitlines() if ln.strip()]
    body = _strip_trailing_signoff(lines) or text
    nl, en = language_scores(body)
    if target_lang == "en":
        return nl >= 3 and nl > en * 2
    return en >= 3 and en > nl * 2


def any_language_mismatch(variants: Sequence[str], target_lang: str | None) -> bool:
    return any(language_mismatch(v, target_lang) for v in variants)


def language_feedback(target_lang: str | None) -> str:
    name = (
        "English (with an English greeting and 'Best regards,\\nHarjot Singh' sign-off)"
        if target_lang == "en"
        else "Dutch"
    )
    return LANGUAGE_MISMATCH_FEEDBACK.format(lang_name=name)


def normalize_variants_signoffs(variants: Iterable[str], *, target_lang: str | None = None) -> list[str]:
    return [normalize_signoff_language(v, target_lang=target_lang) for v in variants]
