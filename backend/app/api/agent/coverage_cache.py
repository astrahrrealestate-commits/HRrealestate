"""A short memory of what a company's message archive covers, so every Astra question does not scan all its messages.

`_message_coverage_fact` grouped the whole `messages` table of the company on each `/api/agent/ask`: one more query
that grows with the archive, on a path that took 9 to 70 seconds (QA bug 11). The counts and dates only move when mail
arrives, so a minute-old answer is as good for a sentence in the prompt. Only the rows are kept: the clock line and
"days ago" are worked out on each call. Per process and lost on restart, which costs one query.
"""

import time
from collections.abc import Callable
from typing import Any
from uuid import UUID

TTL_SEC = 60.0
_rows: dict[UUID, tuple[float, list[tuple[Any, ...]]]] = {}


def cached_rows(
    company_id: UUID,
    load: Callable[[], list[tuple[Any, ...]]],
    *,
    clock: Callable[[], float] = time.monotonic,
) -> list[tuple[Any, ...]]:
    now = clock()
    hit = _rows.get(company_id)
    if hit is not None and now < hit[0]:
        return hit[1]
    rows = load()
    _rows[company_id] = (now + TTL_SEC, rows)
    return rows


def forget(company_id: UUID | None = None) -> None:
    """Drop one company's rows, or all of them (tests)."""
    if company_id is None:
        _rows.clear()
    else:
        _rows.pop(company_id, None)
