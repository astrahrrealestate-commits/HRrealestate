"""Deterministic email signature appending for Gmail sends (never touches WhatsApp)."""

import re

from app.context.persona import clean_signature

_FORWARD_MARKER = "---------- Forwarded message ---------"
_SIGNOFF_LINE = re.compile(
    r"^(?:(?:met\s+)?vriendelijke\s+groet(?:en)?|hartelijke\s+groet(?:en)?|groet(?:en)?|"
    r"(?:best|kind|warm)\s+regards?|regards|sincerely)[,!.]?$",
    re.IGNORECASE,
)


def _append_to_block(text: str, sig: str) -> str:
    clean_body = text.rstrip()
    if not clean_body:
        return sig
    if clean_body.lower().endswith(sig.lower()):
        return clean_body

    body_lines = clean_body.splitlines()
    sig_lines = sig.splitlines()
    last_line = body_lines[-1].strip()
    first_sig = sig_lines[0].strip()

    # If the AI draft already ended with the owner's name (e.g. "Harjot Singh"), avoid repeating it twice.
    if last_line.lower() == first_sig.lower():
        rest = "\n".join(sig_lines[1:]).strip()
        return f"{clean_body}\n{rest}" if rest else clean_body

    # If the body ends right on a sign-off line ("Met vriendelijke groet,"), keep single newline spacing.
    sep = "\n" if _SIGNOFF_LINE.match(last_line) else "\n\n"
    return f"{clean_body}{sep}{sig}"


def append_signature(body: str, raw_signature: object) -> str:
    """Append `raw_signature` cleanly to an email body, placing it above any forwarded block."""
    sig = clean_signature(raw_signature)
    if sig is None:
        return body
    if _FORWARD_MARKER in body:
        head, tail = body.split(_FORWARD_MARKER, 1)
        signed_head = _append_to_block(head, sig)
        return f"{signed_head}\n\n{_FORWARD_MARKER}{tail}"
    return _append_to_block(body, sig)
