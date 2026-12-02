"""What the Super Agent says when the model could not answer.

Only a question that really asks about open work gets the live case list; everything else gets an honest "I can't
answer that right now". Nothing here states a fact about a tenant, unit or contractor.
"""

import re

from app.core.language import detect_language

_OPEN_WORK = re.compile(
    r"\b(open|active|pending|outstanding|openstaande?|actieve?)\s+(cases?|tickets?|requests?|issues?|jobs?|zaken|meldingen)\b"
    r"|\bwhat(?:'s|\s+is)\s+open\b"
    r"|\bwat\s+(?:staat|is)\s+(?:er\s+)?open\b"
    r"|\b(?:cases?|tickets?)\s+(?:status|overview|overzicht)\b",
    re.IGNORECASE,
)

_DEGRADED = (
    "⚠️ **Assistant degraded:** I can't answer that reliably right now (the AI model timed out or was "
    "rate-limited). No automated actions were performed. Please try again in a moment."
)
_DEGRADED_NL = (
    "⚠️ **Assistent tijdelijk beperkt:** Ik kan die vraag nu niet betrouwbaar beantwoorden (time-out of "
    "limiet van het AI-model). Er zijn geen acties uitgevoerd. Probeer het over een moment opnieuw."
)
_NO_ANSWER = "I can't answer that reliably right now. No automated actions were performed."
_NO_ANSWER_NL = "Ik kan die vraag nu niet betrouwbaar beantwoorden. Er zijn geen acties uitgevoerd."


def domain_fallback_answer(query: str, live_cases_text: str = "", is_error: bool = False) -> str:
    """The case list for a question about open work, otherwise a plain statement that no answer could be given."""
    is_nl = detect_language(query) == "nl"
    if _OPEN_WORK.search(query):
        has_cases = bool(live_cases_text) and "no active open" not in live_cases_text.lower()
        if has_cases and "0 active open" not in live_cases_text.lower():
            heading = "**Openstaande zaken in de database:**" if is_nl else "**Open cases in the database:**"
            return f"{heading}\n\n{live_cases_text}"
        return (
            "**Openstaande zaken:** 0 openstaande zaken gevonden in de database."
            if is_nl
            else "**Open cases:** 0 open cases found in the database."
        )
    if is_error:
        return _DEGRADED_NL if is_nl else _DEGRADED
    return _NO_ANSWER_NL if is_nl else _NO_ANSWER
