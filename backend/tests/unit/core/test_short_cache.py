"""One read shared for a few seconds, a private copy for every caller, and nothing shared across keys."""

import pytest

from app.core import short_cache
from app.core.short_cache import ShortCache


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    ticks = [100.0]
    monkeypatch.setattr(short_cache, "ENABLED", True)  # the suite-wide switch is off; these tests are about the cache
    monkeypatch.setattr(short_cache.time, "monotonic", lambda: ticks[0])
    return ticks


def test_a_second_call_within_the_window_does_not_load_again(clock: list[float]) -> None:
    loads: list[int] = []
    cache: ShortCache[str, list[int]] = ShortCache(15.0)

    def load() -> list[int]:
        loads.append(1)
        return [len(loads)]

    first = cache.get_or_load("a", load)
    clock[0] += 14
    assert cache.get_or_load("a", load) == first
    assert len(loads) == 1
    clock[0] += 2  # 16 s after the first load
    assert cache.get_or_load("a", load) != first
    assert len(loads) == 2


def test_keys_never_share_a_value() -> None:
    cache: ShortCache[str, str] = ShortCache(15.0)
    assert (cache.get_or_load("mine", lambda: "m"), cache.get_or_load("theirs", lambda: "t")) == ("m", "t")


def test_a_callers_changes_never_reach_the_next_caller() -> None:
    cache: ShortCache[str, list[dict[str, str]]] = ShortCache(15.0)
    first = cache.get_or_load("a", lambda: [{"id": "1"}])
    first[0]["id"] = "changed"
    first.clear()
    assert cache.get_or_load("a", lambda: [{"id": "never loaded"}]) == [{"id": "1"}]


@pytest.mark.parametrize("seconds", [0.0, -1.0])
def test_no_window_always_loads(seconds: float) -> None:
    cache: ShortCache[str, int] = ShortCache(seconds)
    n = iter(range(10))
    assert [cache.get_or_load("a", lambda: next(n)) for _ in range(3)] == [0, 1, 2]


def test_the_suite_wide_switch_turns_every_cache_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(short_cache, "ENABLED", False)
    cache: ShortCache[str, int] = ShortCache(15.0)
    n = iter(range(10))
    assert [cache.get_or_load("a", lambda: next(n)) for _ in range(2)] == [0, 1]


def test_clear_forgets_everything() -> None:
    cache: ShortCache[str, int] = ShortCache(15.0)
    n = iter(range(10))
    cache.get_or_load("a", lambda: next(n))
    cache.clear()
    assert cache.get_or_load("a", lambda: next(n)) == 1
