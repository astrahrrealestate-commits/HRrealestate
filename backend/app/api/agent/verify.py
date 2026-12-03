"""What Astra says when something cannot be verified (spec 2026-12-03 section 3): plainly, performing nothing, and never
guessing. Pure: names come from the plan (model text, so sanitised), the known names from the company's rows."""

from collections.abc import Collection, Sequence
from uuid import UUID

from rapidfuzz import fuzz, process

from app.api.agent.turn_budget import TOO_SLOW
from app.llm.agents.owner_qa import CaseBrief
from app.pipeline.concierge_sanitize import plain_line, redact_contact

PLAN_UNREADABLE = "I could not process that, so nothing was done. Please ask it again, perhaps in other words."
MODEL_DOWN = "I couldn't reach the AI model just now, so nothing was done. Please ask again in a minute."
CANNOT_ANSWER = "I can't answer that reliably right now. No actions were performed."
REST_UNANSWERED = "I couldn't answer the rest of your question."
LIMIT_REACHED = "The AI limit for now is reached, so nothing was done. Inbox, approvals and your tasks still work."
CLOSE_SCORE = 70.0
MAX_SUGGESTED = 3
MAX_SHOWN_NAME = 80
_MARKUP = str.maketrans("", "", "[]<>*_`|#")  # without brackets no markdown link forms
_NOT_FOUND = {
    "en": "I don't have “{name}” in your records.",
    "nl": "Ik heb “{name}” niet in uw gegevens.",
}
_MEANT = {"en": " Did you mean: {options}?", "nl": " Bedoelde u: {options}?"}
_WHICH = {"en": "Which one do you mean?", "nl": "Welke bedoelt u?"}
_DUTCH = {
    PLAN_UNREADABLE: "Ik kon dit niet verwerken, dus er is niets gedaan. Vraag het opnieuw, eventueel anders.",
    MODEL_DOWN: "Ik kon het AI-model zojuist niet bereiken, dus er is niets gedaan. Vraag het over een minuut opnieuw.",
    CANNOT_ANSWER: "Ik kan dat nu niet betrouwbaar beantwoorden. Er zijn geen acties uitgevoerd.",
    REST_UNANSWERED: "De rest van uw vraag kon ik niet beantwoorden.",
    LIMIT_REACHED: "De AI-limiet is voor nu bereikt, dus er is niets gedaan. Inbox, goedkeuringen en taken werken nog.",
    TOO_SLOW: "Dit duurde langer dan ik per vraag toesta. Vraag het opnieuw, of beperk het tot één huurder of mail.",
}


def _words(text: str) -> set[str]:
    return {word.strip(".,;:!?()'\"“”") for word in text.casefold().split()} - {""}


def _on_file(name: str, known: Sequence[str]) -> bool:
    """Every word of the name is a whole word of one record: "Prinsengracht 1" is not "Prinsengracht 10"."""
    wanted = _words(name)
    return any(wanted <= _words(item) for item in known)


def localised(text: str, language: str) -> str:
    """`text` with each of Astra's fixed failure sentences in the language he wrote in."""
    if language != "nl":
        return text
    for english, dutch in _DUTCH.items():
        text = text.replace(english, dutch)
    return text


def shown_name(text: str) -> str:
    """A name or label as Astra may write it. It may come from a mail's From line: links, addresses and numbers are
    redacted, markdown characters dropped, and it is cut short."""
    # markup out first: a value split by it ("NL91_ABNA…") would otherwise be put together after redaction
    return redact_contact(plain_line(text).translate(_MARKUP)).strip()[:MAX_SHOWN_NAME]


def close_matches(name: str, known: Sequence[str], language: str) -> str:
    """ " Did you mean: …?" with the records closest to `name`, or nothing."""
    shown = [clean for item in known if (clean := shown_name(item))]
    close = process.extract(name, shown, scorer=fuzz.WRatio, score_cutoff=CLOSE_SCORE, limit=MAX_SUGGESTED)
    if not close:
        return ""
    return _MEANT.get(language, _MEANT["en"]).format(options=", ".join(item for item, _, _ in close))


def candidates(matched: Collection[UUID], briefs: Sequence[CaseBrief]) -> list[str]:
    """The labels of the cases the server matched to names in the question: real ones to choose from."""
    return [b.label for b in briefs if b.case_id in matched][:MAX_SUGGESTED]


def which_one(labels: Sequence[str], language: str) -> str:
    """Asked when a step's case could not be verified; nothing when there is no real match to offer."""
    if not labels:
        return ""
    lines = "\n".join(f"- {shown_name(label)}" for label in labels)
    return f"{_WHICH.get(language, _WHICH['en'])}\n{lines}"


def unmatched_note(
    names: Sequence[str],
    known: Sequence[str],
    language: str,
    said: str | None = None,
    offered: Sequence[str] | None = None,
) -> str:
    """A sentence for each name the plan could not match and the records really do not hold, with close matches. With
    `said` (the owner's message) a name he did not write is dropped: the plan is model output and is not echoed.
    `offered`: the records that may be suggested (default: all of `known`); unclassified senders are left out."""
    lang = language if language in _NOT_FOUND else "en"
    lines: list[str] = []
    for raw in names:
        name = shown_name(raw)
        if not name or _on_file(name, known) or (said is not None and not _words(name) <= _words(said)):
            continue
        suggest = known if offered is None else offered
        lines.append(_NOT_FOUND[lang].format(name=name) + close_matches(name, suggest, lang))
    return "\n".join(lines)
