from unittest.mock import MagicMock
from uuid import uuid4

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
    notes, verified = inspect_ticket_references(session, company_id, msg_text)

    assert len(notes) == 1
    assert "Found in BRIXX records" in notes[0]
    assert "10482" in notes[0]
    assert verified == "10482"
