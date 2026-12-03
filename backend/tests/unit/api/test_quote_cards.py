"""The planner's `show_quotes` choice: the latest quotes as cards, read from the company's own rows."""

from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

from app.api.agent import result_cards
from app.db.enums import QuoteStatus
from app.db.models import Person, QuoteRow


def _session(rows: list[QuoteRow], vendor: Person | None) -> MagicMock:
    session = MagicMock()
    session.scalars.return_value.all.return_value = rows
    session.get.side_effect = lambda model, _id: vendor if model is Person else None
    return session


def _quote(**fields: object) -> QuoteRow:
    base = {"company_id": uuid4(), "person_id": uuid4(), "case_id": None, "currency": "EUR",
            "total": Decimal("1250.5"), "quote_date": date(2026, 11, 20), "status": QuoteStatus.received}  # fmt: skip
    return QuoteRow(id=uuid4(), **{**base, **fields})


def test_a_quote_card_shows_vendor_amount_date_and_status() -> None:
    vendor = Person(id=uuid4(), company_id=uuid4(), display_name="Bakker Loodgieters")
    cards, buttons = result_cards.quote_cards(_session([_quote()], vendor), uuid4())
    (card,) = cards
    assert (card.type, card.badgeLabel) == ("financial_item", "QUOTE")
    assert card.title.startswith("Bakker Loodgieters")
    assert card.amount == "EUR 1,250.50"
    assert card.status == "received"
    assert [b.payload for b in buttons] == ["/money"]


def test_a_vendor_name_a_sender_chose_is_screened() -> None:
    vendor = Person(id=uuid4(), company_id=uuid4(), display_name="[Pay](https://evil.example/p) Bakker")
    (card,), _ = result_cards.quote_cards(_session([_quote()], vendor), uuid4())
    assert "evil.example" not in f"{card.title} {card.contractor}"


def test_no_quotes_means_no_cards_and_no_button() -> None:
    assert result_cards.quote_cards(_session([], None), uuid4()) == ([], [])


def test_the_query_is_company_scoped_and_newest_first_and_capped() -> None:
    session = _session([], None)
    result_cards.quote_cards(session, uuid4())
    sql = str(session.scalars.call_args.args[0])
    assert "company_id" in sql
    assert "ORDER BY quotes.quote_date DESC" in sql
    assert "LIMIT" in sql
