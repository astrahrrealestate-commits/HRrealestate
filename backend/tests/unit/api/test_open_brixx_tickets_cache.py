"""The dashboard calls (pulse, attention, categories, properties) share one read of the open BRIXX tickets.

Each of them used to re-read the whole ticket mirror (every ticket ever, its types, places, units, people and cases)
and rebuild every row, several times per page load and again on every poll. Tickets change when BRIXX syncs, so a few
seconds old is as good as live.
"""

from typing import Any
from uuid import uuid4

import pytest

from app.api.maintenance import brixx_tickets as module


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, bool]]:
    calls: list[tuple[Any, bool]] = []

    def fake(session: Any, company_id: Any, *, open_only: bool = False, contacts: bool = True) -> list[dict[str, Any]]:
        calls.append((company_id, open_only))
        return [{"id": f"brixx-{len(calls)}"}]

    monkeypatch.setattr(module, "brixx_tickets", fake)
    monkeypatch.setattr(module, "OPEN_TICKETS_SECONDS", 15.0)
    module._open_cache.clear()
    return calls


def test_a_second_call_within_the_window_does_not_read_the_mirror_again(
    reads: list[tuple[Any, bool]], monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [100.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: clock[0])
    company = uuid4()
    first = module.open_brixx_tickets(None, company)  # type: ignore[arg-type]
    clock[0] += 14.0
    assert module.open_brixx_tickets(None, company) == first  # type: ignore[arg-type]
    assert len(reads) == 1
    clock[0] += 2.0  # 16 s after the first read
    assert module.open_brixx_tickets(None, company) != first  # type: ignore[arg-type]
    assert len(reads) == 2


def test_companies_never_share_a_read(reads: list[tuple[Any, bool]]) -> None:
    mine, theirs = uuid4(), uuid4()
    module.open_brixx_tickets(None, mine)  # type: ignore[arg-type]
    module.open_brixx_tickets(None, theirs)  # type: ignore[arg-type]
    assert [c for c, _ in reads] == [mine, theirs]


def test_a_zero_window_always_reads(reads: list[tuple[Any, bool]], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "OPEN_TICKETS_SECONDS", 0.0)
    company = uuid4()
    module.open_brixx_tickets(None, company)  # type: ignore[arg-type]
    module.open_brixx_tickets(None, company)  # type: ignore[arg-type]
    assert len(reads) == 2


def test_the_callers_copy_cannot_change_what_the_next_caller_gets(reads: list[tuple[Any, bool]]) -> None:
    company = uuid4()
    first = module.open_brixx_tickets(None, company)  # type: ignore[arg-type]
    first[0]["id"] = "changed"
    first.clear()
    assert module.open_brixx_tickets(None, company) == [{"id": "brixx-1"}]  # type: ignore[arg-type]
