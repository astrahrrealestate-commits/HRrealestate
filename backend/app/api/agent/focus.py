"""What a Super Agent conversation is "about": set by what was discussed, never guessed from the portfolio."""

from collections.abc import Mapping
from typing import Any

# preview-card field -> focus_state key
_FROM_CARD = {
    "caseId": "case_id",
    "unitLabel": "unit_label",
    "recipient": "recipient",
    "contractor": "contractor",
    "actionId": "last_action_id",
    "channel": "channel",
    "category": "category",
    "senderRole": "sender_role",
    "personId": "person_id",
    "threadKey": "thread_key",
}
# cards about the whole company (a proposed standing rule), never about what this conversation discusses
_NOT_A_FOCUS = frozenset({"memory_item"})

NEW_CHAT_FACT = (
    "This is a new conversation: the owner has said nothing earlier in it. The cases listed here are portfolio data, "
    "not something the owner told you, so never say they mentioned a property, tenant or ticket unless it is in the "
    "conversation history."
)


def next_focus(current: Mapping[str, Any], card: Mapping[str, Any] | None) -> dict[str, Any]:
    """The focus after a turn: the old one plus whatever the turn's preview card names. No card (or a standing-rule
    card), no change."""
    focus = dict(current)
    if card and card.get("type") not in _NOT_A_FOCUS:
        for field, key in _FROM_CARD.items():
            if card.get(field):
                focus[key] = str(card[field])
    return focus


def switch_focus(
    current: Mapping[str, Any],
    *,
    open_case_id: str | None = None,
    open_thread_key: str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Re-anchor conversation focus when the owner explicitly selects a different screen item.

    Preserves conversation history while dropping stale entity hints (recipient, unit, contractor, old case)
    from an earlier item so pronouns like 'this mail' resolve to the newly opened item.
    """
    prev_case = str(current.get("case_id") or "")
    prev_thread = str(current.get("thread_key") or "")
    new_case = (open_case_id or "").strip()
    new_thread = (open_thread_key or "").strip()

    if new_case:
        switched = bool(prev_case and prev_case != new_case) or bool(
            not prev_case and prev_thread and new_thread and prev_thread != new_thread
        )
        if switched or not current:
            reanchored: dict[str, Any] = {"case_id": new_case}
            if new_thread:
                reanchored["thread_key"] = new_thread
            return reanchored, switched
        return dict(current), False

    if new_thread:
        switched = bool(prev_thread and prev_thread != new_thread) or bool(prev_case)
        if switched or not current:
            return {"thread_key": new_thread}, switched
        return dict(current), False

    return dict(current), False


def new_chat_fact(prior_turns: int) -> str:
    """A line for the agent's context when nothing has been said in this conversation yet."""
    return NEW_CHAT_FACT if prior_turns == 0 else ""
