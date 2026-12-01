"""Super Agent replies that need no model: greetings, and the notice when every model provider failed."""

_HELLO = (
    "Hi, I'm Astra. Ask me about open tickets, tenants waiting for a reply, rent or documents, or ask me to draft a "
    "message. Nothing is sent until you approve it."
)
_THANKS = "You're welcome."
_GREETINGS = {
    **dict.fromkeys(("hi", "hello", "hey", "hoi", "hallo"), _HELLO),
    **dict.fromkeys(("thanks", "thank you"), _THANKS),
}

PLANNER_DOWN = "I couldn't reach the AI model just now, so nothing was done. Please ask again in a minute."


def greeting_reply(query: str) -> str | None:
    """The canned reply when the whole message is a greeting or a thank-you; None for any real request."""
    return _GREETINGS.get(query.strip().rstrip("!.? ").lower())
