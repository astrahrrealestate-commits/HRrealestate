from datetime import UTC, datetime
from uuid import uuid4

from app.api.agent.result_cards import thread_title
from app.api.agent.routes import (
    AssistantCardData,
    CardActionData,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationSummaryItem,
    TurnReplayItem,
    UpdateConversationRequest,
)


def test_a_thread_is_titled_by_how_its_first_question_begins() -> None:
    assert thread_title("what is the status of the water leak?") == "What is the status of the water leak"
    long = thread_title("who among all the tenants of the Amsterdam buildings has not answered us yet")
    assert long.endswith("\u2026")
    assert len(long) <= 49
    assert thread_title("  ?! ") == "Conversation"


def test_conversation_summary_schemas():
    item = ConversationSummaryItem(
        id=str(uuid4()),
        title="Keizersgracht Leak",
        last_turn_at=datetime.now(UTC).isoformat(),
        snippet="Kevin van Dijk dispatched",
        pinned=True,
        time_bucket="Today",
    )
    res = ConversationListResponse(conversations=[item])
    assert len(res.conversations) == 1
    assert res.conversations[0].pinned is True
    assert res.conversations[0].time_bucket == "Today"


def test_turn_replay_schema():
    action = CardActionData(
        label="Open in WhatsApp", kind="open_external", targetUrl="https://wa.me/31612345678", variant="whatsapp"
    )
    card = AssistantCardData(
        id="card-1",
        type="draft_message",
        badgeLabel="DRAFT",
        badgeColor="orange",
        title="Draft · WhatsApp",
        channel="whatsapp",
        recipient="+31612345678",
        body="Hello from EstateOS",
        actions=[action],
    )
    turn = TurnReplayItem(
        id=str(uuid4()),
        sender="assistant",
        text="I prepared a draft reply.",
        timestamp="12:30",
        steps=["Checked tickets", "Drafted reply"],
        cards=[card],
        suggestedPrompts=["Send WhatsApp now", "Make reply firmer", "Open in Inbox"],
    )
    detail = ConversationDetailResponse(
        id=str(uuid4()),
        title="Pipe Leak",
        pinned=False,
        last_turn_at=datetime.now(UTC).isoformat(),
        focus_state={"case_id": "c-123", "contractor": "Kevin"},
        turns=[turn],
    )
    assert len(detail.turns) == 1
    assert detail.turns[0].cards[0].channel == "whatsapp"
    assert detail.focus_state["contractor"] == "Kevin"


def test_update_conversation_schema():
    req = UpdateConversationRequest(title="Renamed Thread", pinned=True, hidden=False)
    assert req.title == "Renamed Thread"
    assert req.pinned is True
    assert req.hidden is False
