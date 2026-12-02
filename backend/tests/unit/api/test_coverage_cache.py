from uuid import uuid4

from app.api.agent import coverage_cache


def _clock(values: list[float]):
    it = iter(values)
    return lambda: next(it)


def test_a_company_is_read_once_inside_the_minute_and_again_after_it() -> None:
    coverage_cache.forget()
    company = uuid4()
    loads: list[int] = []

    def load() -> list[tuple[int]]:
        loads.append(1)
        return [(len(loads),)]

    clock = _clock([0.0, 10.0, 59.9, 60.1])
    assert coverage_cache.cached_rows(company, load, clock=clock) == [(1,)]
    assert coverage_cache.cached_rows(company, load, clock=clock) == [(1,)]
    assert coverage_cache.cached_rows(company, load, clock=clock) == [(1,)]
    assert coverage_cache.cached_rows(company, load, clock=clock) == [(2,)]
    assert len(loads) == 2


def test_companies_never_share_rows() -> None:
    coverage_cache.forget()
    a, b = uuid4(), uuid4()
    assert coverage_cache.cached_rows(a, lambda: [("a",)]) == [("a",)]
    assert coverage_cache.cached_rows(b, lambda: [("b",)]) == [("b",)]
    assert coverage_cache.cached_rows(a, lambda: [("changed",)]) == [("a",)]
    coverage_cache.forget(a)
    assert coverage_cache.cached_rows(a, lambda: [("fresh",)]) == [("fresh",)]
    assert coverage_cache.cached_rows(b, lambda: [("changed",)]) == [("b",)]
