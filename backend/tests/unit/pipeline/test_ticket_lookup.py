from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.pipeline.ticket_lookup import extract_ticket_candidates, inspect_ticket_references


def test_extract_ticket_candidates() -> None:
    # Various ways tenants and contractors write ticket references
    text1 = "I have raised ticket for maintenance. Ticket id:122334455 please help."
    assert extract_ticket_candidates(text1) == ["122334455"]

    text2 = "Regarding ticket #99887 and werkbon: 44556. Also BRIXX-10293."
    assert extract_ticket_candidates(text2) == ["99887", "44556", "10293"]

    text3 = "Here is ticket 55443 regarding the leaking pipe."
    assert extract_ticket_candidates(text3) == ["55443"]

    text4 = "Please create a ticket for maintenance."
    assert extract_ticket_candidates(text4) == []


def test_inspect_ticket_references_not_found() -> None:
    session = MagicMock()
    # Mocking no row found in brixx.tst_ticket or cases
    session.execute.return_value.first.return_value = None

    company_id = uuid4()
    msg_text = "Ticket id:122334455 for my apartment."
    notes, verified = inspect_ticket_references(session, company_id, msg_text)

    assert len(notes) == 1
    assert "NOT FOUND" in notes[0]
    assert "122334455" in notes[0]
    assert verified is None


def test_inspect_ticket_references_found() -> None:
    session = MagicMock()
    # Mock row found in brixx.tst_ticket
    mock_row = MagicMock()
    mock_row.tst_ticketid = 10482
    mock_row.titel = "Leaking radiator"
    mock_row.dmticketstatus = "in behandeling"
    mock_row.datumgesloten = None
    session.execute.return_value.first.return_value = mock_row

    company_id = uuid4()
    msg_text = "Regarding ticket #10482"
    notes, verified = inspect_ticket_references(session, company_id, msg_text, own_ref="10482")

    assert len(notes) == 1
    assert "Found in BRIXX records" in notes[0]
    assert "10482" in notes[0]
    assert verified == "10482"


@pytest.mark.parametrize(
    "ordinary",
    [
        "Een nieuwe melding nodig",
        "Ik doe de melding nogmaals",
        "De melding nota is ontvangen",
        "work order notification",
        "ticket identification",
    ],
)
def test_ordinary_words_are_not_ticket_numbers(ordinary: str) -> None:
    assert extract_ticket_candidates(ordinary) == []


def test_abbreviated_number_keyword_is_read() -> None:
    assert extract_ticket_candidates("Melding nr. 55") == ["55"]


def _brixx_session(status: str = "in behandeling") -> MagicMock:
    session = MagicMock()
    row = MagicMock()
    row.titel = "Lekkage bij Jansen, Kerkstraat 4"
    row.dmticketstatus = status
    row.datumgesloten = None
    session.execute.return_value.first.return_value = row
    return session


def test_note_never_repeats_the_ticket_title() -> None:
    notes, _ = inspect_ticket_references(_brixx_session(), uuid4(), "ticket #10482", own_ref="10482")
    assert "Kerkstraat" not in notes[0]


def test_status_of_a_ticket_that_is_not_this_cases_is_withheld() -> None:
    notes, verified = inspect_ticket_references(_brixx_session(), uuid4(), "ticket #10482", own_ref="999")
    assert "in behandeling" not in notes[0]
    assert "not linked to this conversation" in notes[0]
    assert verified is None


def test_status_of_this_cases_ticket_is_given() -> None:
    notes, verified = inspect_ticket_references(_brixx_session(), uuid4(), "ticket #10482", own_ref="10482")
    assert "in behandeling" in notes[0]
    assert verified == "10482"


def test_a_failed_lookup_never_says_the_ticket_does_not_exist() -> None:
    session = MagicMock()
    session.execute.side_effect = [RuntimeError("relation missing"), MagicMock(first=lambda: None)]
    notes, verified = inspect_ticket_references(session, uuid4(), "ticket #10482")
    assert notes == ()
    assert verified is None


def test_only_the_first_five_references_are_looked_up() -> None:
    session = _brixx_session()
    notes, _ = inspect_ticket_references(session, uuid4(), " ".join(f"ticket #{n}" for n in range(100, 140)))
    assert len(notes) == 5
