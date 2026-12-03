"""A draft that reused chat text, an earlier turn or a lookup says so on the Inbox approval card too, not only in the
chat answer (security review of ADR 0026)."""

from app.api.inbox.routes import _build_drafts
from app.db.models import ActionRow
from app.pipeline.concierge_proposals import FROM_CHAT_NOTE, FROM_EARLIER_NOTE, FROM_LOOKUP_NOTE, draft_notes


def _action(**payload: object) -> ActionRow:
    return ActionRow(payload={"body_variants": ["Hallo", "Hi"], **payload})


def test_every_variant_of_the_card_carries_the_notes() -> None:
    gmail, whatsapp, _ = _build_drafts(_action(draft_notes=[FROM_CHAT_NOTE]), "Piet")
    assert [d["notes"] for d in gmail + whatsapp] == [[FROM_CHAT_NOTE]] * 4


def test_an_ordinary_draft_has_no_notes() -> None:
    gmail, _, _ = _build_drafts(_action(), "Piet")
    assert [d["notes"] for d in gmail] == [[], []]


def test_notes_are_only_the_fixed_texts() -> None:
    gmail, _, _ = _build_drafts(_action(draft_notes=[FROM_EARLIER_NOTE, "<script>x</script>", 7]), "Piet")
    assert gmail[0]["notes"] == [FROM_EARLIER_NOTE]


def test_each_source_of_reused_text_adds_its_note() -> None:
    assert draft_notes(chat=True, earlier=False, lookup=False) == [FROM_CHAT_NOTE]
    assert draft_notes(chat=False, earlier=True, lookup=True) == [FROM_EARLIER_NOTE, FROM_LOOKUP_NOTE]
    assert draft_notes(chat=False, earlier=False, lookup=False) == []
