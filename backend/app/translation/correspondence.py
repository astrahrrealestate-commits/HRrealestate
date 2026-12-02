"""Business-correspondence salutation and sign-off normalization for translations (Bug 31)."""

import re

_SIR_MADAM_NL_RE = re.compile(
    r"^(\s*)(?:lieve?|lief)\s+(heer\s*/\s*mevrouw|heer\s+of\s+mevrouw|mevrouw\s*/\s*heer|heer|mevrouw)(\b.*)$",
    re.IGNORECASE,
)
_DEAR_SALUTATION_RE = re.compile(
    r"^(\s*)(?:lieve?|lief)(\s+(?:[A-Z\u00C0-\u00DE][\w\u00C0-\u017F'’.-]*|all|allen|allemaal|iedereen)\b.*)$"
)
_DEAR_SOURCE_LINE_RE = re.compile(r"^\s*dear\s+(.+)$", re.IGNORECASE)
_SIR_MADAM_SOURCE_RE = re.compile(r"^\s*dear\s+(sir\s*(?:/|or)\s*madam|sir|madam)\b", re.IGNORECASE)


def normalize_business_translation(translated: str, *, target: str, source_text: str | None = None) -> str:
    """Fix literal intimate salutations (`Lieve <Name>`) when translating business mail into Dutch."""
    if target != "nl" or not translated:
        return translated

    src_lines = source_text.splitlines() if source_text else []
    out_lines = translated.splitlines()
    changed = False

    for idx, line in enumerate(out_lines):
        if idx >= 5 and line.strip():
            # Only inspect lines corresponding to a greeting or where a matching `Dear ...` line exists.
            src_line = src_lines[idx] if idx < len(src_lines) else ""
            if not _DEAR_SOURCE_LINE_RE.match(src_line):
                continue
        src_line = src_lines[idx] if idx < len(src_lines) else ""
        if _SIR_MADAM_NL_RE.match(line):
            out_lines[idx] = _SIR_MADAM_NL_RE.sub(r"\1Geachte \2\3", line, count=1)
            changed = True
            continue
        if (
            src_line
            and _SIR_MADAM_SOURCE_RE.match(src_line)
            and re.match(r"^\s*(?:lieve?|lief)\b", line, re.IGNORECASE)
        ):
            out_lines[idx] = re.sub(r"^(\s*)(?:lieve?|lief)\b", r"\1Geachte", line, count=1, flags=re.IGNORECASE)
            changed = True
            continue
        if _DEAR_SALUTATION_RE.match(line) or (
            src_line
            and _DEAR_SOURCE_LINE_RE.match(src_line)
            and re.match(r"^\s*(?:lieve?|lief)\b", line, re.IGNORECASE)
        ):
            out_lines[idx] = re.sub(r"^(\s*)(?:lieve?|lief)\b", r"\1Beste", line, count=1, flags=re.IGNORECASE)
            changed = True

    return "\n".join(out_lines) if changed else translated
