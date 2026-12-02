"""Super Agent replies that need no model: greetings, and the notice when every model provider failed."""

_HELLO = (
    "Hi, I'm Astra. Ask me about open tickets, tenants waiting for a reply, rent or documents, or ask me to draft a "
    "message. Nothing is sent until you approve it."
)
_HELLO_NL = (
    "Hoi, ik ben Astra. Stel gerust een vraag over openstaande tickets, huurders, huur of documenten, of vraag me een "
    "conceptbericht op te stellen. Er wordt niets verstuurd zonder uw goedkeuring."
)
_THANKS = "You're welcome."
_THANKS_NL = "Graag gedaan."
_GREETINGS = {
    **dict.fromkeys(("hi", "hello", "hey"), _HELLO),
    **dict.fromkeys(("hoi", "hallo", "goedemorgen", "goedemiddag", "goedenavond"), _HELLO_NL),
    **dict.fromkeys(("thanks", "thank you"), _THANKS),
    **dict.fromkeys(("bedankt", "dank", "dankjewel", "dank je", "dank u"), _THANKS_NL),
}

PLANNER_DOWN = "I couldn't reach the AI model just now, so nothing was done. Please ask again in a minute."


def greeting_reply(query: str) -> str | None:
    """The canned reply when the whole message is a greeting or a thank-you; None for any real request."""
    return _GREETINGS.get(query.strip().rstrip("!.? ").lower())
