"""The dashboard calls (pulse, attention, categories, properties) share one read of a company's open BRIXX tickets."""

from typing import Any
from uuid import uuid4

import pytest

from app.api.maintenance import brixx_tickets as module
from app.core import short_cache


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, bool]]:
    calls: list[tuple[Any, bool]] = []

    def fake(session: Any, company_id: Any, *, open_only: bool = False, contacts: bool = True) -> list[dict[str, Any]]:
        calls.append((company_id, open_only and not contacts))
        return [{"id": f"brixx-{len(calls)}"}]

    monkeypatch.setattr(module, "brixx_tickets", fake)
    monkeypatch.setattr(short_cache, "ENABLED", True)
    module._open_tickets.clear()
    return calls


def test_the_second_call_reads_nothing_and_asks_for_open_tickets_without_contacts(
    reads: list[tuple[Any, bool]],
) -> None:
    company = uuid4()
    first = module.open_brixx_tickets(None, company)  # type: ignore[arg-type]
    assert module.open_brixx_tickets(None, company) == first  # type: ignore[arg-type]
    assert reads == [(company, True)]


def test_companies_never_share_a_read(reads: list[tuple[Any, bool]]) -> None:
    mine, theirs = uuid4(), uuid4()
    module.open_brixx_tickets(None, mine)  # type: ignore[arg-type]
    module.open_brixx_tickets(None, theirs)  # type: ignore[arg-type]
    assert [c for c, _ in reads] == [mine, theirs]


def test_a_callers_changes_do_not_reach_the_next_caller(reads: list[tuple[Any, bool]]) -> None:
    company = uuid4()
    module.open_brixx_tickets(None, company)[0]["id"] = "changed"  # type: ignore[arg-type]
    assert module.open_brixx_tickets(None, company) == [{"id": "brixx-1"}]  # type: ignore[arg-type]
