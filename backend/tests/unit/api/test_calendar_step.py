"""A `calendar` step is structured (concierge/v14): the planner says look up or book, and who and where; the names are
found in the company's own rows, and anything not found is said, never guessed."""

from typing import Any
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.api.agent import calendar_step
from app.contracts import Intent, PlanStep
from app.db.enums import PersonKind
from app.db.models import Person, Unit
from app.pipeline import named_records

COMPANY = uuid4()
UNIT = Unit(id=uuid4(), company_id=COMPANY, address="Keizersgracht 42-A")
PLUMBER = Person(id=uuid4(), company_id=COMPANY, kind=PersonKind.contractor, display_name="Jan de Vries")


def _step(**fields: Any) -> PlanStep:
    base: dict[str, Any] = {"intent": Intent.calendar, "case_id": None, "task_ref": None, "view": None}
    return PlanStep(**base, **{"text": "book a visit Friday at 10:00", **fields})


def _resolve(step: PlanStep) -> calendar_step.Resolved:
    session = MagicMock()
    session.__enter__.return_value = session

    def scalars(query: object) -> MagicMock:
        text = str(query).lower()
        found = [UNIT] if "from units" in text else [PLUMBER] if "from people" in text else []
        result = MagicMock()
        result.all.return_value = found
        result.first.return_value = None
        return result

    session.scalars.side_effect = scalars
    client = MagicMock()
    client.list_events.return_value = []
    with (
        patch.object(calendar_step, "Session", return_value=session),
        patch.object(calendar_step, "get_calendar_client", return_value=client),
    ):
        return calendar_step.resolve_calendar(step, MagicMock(), COMPANY)


def test_a_step_that_says_neither_look_up_nor_book_asks_which() -> None:
    answer, card, _, _ = _resolve(_step())
    assert answer == calendar_step.LOOK_OR_BOOK
    assert card is None


def test_show_lists_the_visits_and_books_nothing() -> None:
    answer, card, actions, _ = _resolve(_step(calendar_action="show", text="show visits"))
    assert answer is not None
    assert "appointments" in answer
    assert card is None
    assert [a.label for a in actions] == ["Open Calendar"]


@pytest.mark.parametrize(
    ("fields", "named"), [({"place": "Dorpsstraat 9"}, "Dorpsstraat 9"), ({"person": "Piet Bakker"}, "Piet Bakker")]
)
def test_a_name_that_is_not_in_the_records_is_said_and_nothing_is_booked(fields: dict[str, str], named: str) -> None:
    answer, card, actions, _ = _resolve(_step(calendar_action="book", **fields))
    assert answer is not None
    assert named in answer
    assert (card, actions) == (None, [])


def test_booking_with_nobody_and_nowhere_asks_for_the_details() -> None:
    answer, card, _, _ = _resolve(_step(calendar_action="book"))
    assert answer == calendar_step.WHO_AND_WHEN
    assert card is None


def test_a_near_miss_offers_the_name_on_file_and_still_books_nothing() -> None:
    answer, card, actions, _ = _resolve(_step(calendar_action="book", place="Keizergracht 42-A"))
    assert answer is not None
    assert "Did you mean: Keizersgracht 42-A?" in answer
    assert (card, actions) == (None, [])


@pytest.mark.parametrize(
    ("place", "units", "found"),
    [
        ("Prinsengracht 99", ["Prinsengracht 1"], []),
        ("Dam 5", ["Dam 5"], ["Dam 5"]),
        ("Keizersgracht", ["Keizersgracht 42-A"], ["Keizersgracht 42-A"]),
        ("Dam", ["Dam 5", "Dam 7"], ["Dam 5", "Dam 7"]),
    ],
)
def test_a_place_matches_whole_words_only(place: str, units: list[str], found: list[str]) -> None:
    session = MagicMock()
    session.scalars.return_value.all.return_value = [Unit(id=uuid4(), company_id=COMPANY, address=u) for u in units]
    assert [u.address for u in named_records.units_matching(session, COMPANY, place)] == found


def test_two_people_of_one_name_are_asked_about_not_called_unknown() -> None:
    jans = [
        Person(id=uuid4(), company_id=COMPANY, kind=PersonKind.tenant, display_name=n) for n in ("Jan Smit", "Jan Bos")
    ]
    with patch.object(calendar_step, "people_matching", return_value=jans):
        answer, card, _, _ = _resolve(_step(calendar_action="book", person="Jan"))
    assert answer is not None
    assert "Which one do you mean?" in answer
    assert "Jan Smit" in answer
    assert "Jan Bos" in answer
    assert card is None
