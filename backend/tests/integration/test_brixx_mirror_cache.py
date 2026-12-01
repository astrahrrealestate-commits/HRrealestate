"""The sync asks for a mirror table's columns once per table per tick; the catalog is read once, not every time."""

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import Engine, event

from app.directory.brixx import mirror as mirror_module
from app.directory.brixx.mirror import mirror_columns
from tests.integration.brixx_support import MirrorSchema, mirror_schema, plain_table_info, versioned_table_info

pytestmark = pytest.mark.integration


@pytest.fixture
def mirror(migrated_engine: Engine) -> Iterator[MirrorSchema]:
    with mirror_schema(migrated_engine) as schema:
        yield schema


@contextmanager
def _statements(engine: Engine) -> Iterator[list[str]]:
    seen: list[str] = []

    def record(_conn: object, _cursor: object, statement: str, *_rest: object) -> None:
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", record)


def _lookup(mirror: MirrorSchema) -> dict[str, str] | None:
    with mirror.session() as session:
        return mirror_columns(session, plain_table_info())


def test_second_lookup_reads_no_catalog(mirror: MirrorSchema) -> None:
    mirror.create(plain_table_info())
    first = _lookup(mirror)
    with _statements(mirror.engine) as seen:
        second = _lookup(mirror)
    assert second == first
    assert first is not None
    assert seen == []


def test_a_missing_table_is_looked_up_again(mirror: MirrorSchema) -> None:
    assert _lookup(mirror) is None
    mirror.create(plain_table_info())
    assert _lookup(mirror) is not None


def test_columns_are_read_again_after_the_ttl(mirror: MirrorSchema, monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr(mirror_module.time, "monotonic", lambda: now[0])
    mirror.create(plain_table_info())
    _lookup(mirror)
    now[0] += mirror_module.COLUMNS_TTL_S + 1
    with _statements(mirror.engine) as seen:
        _lookup(mirror)
    assert seen


def test_schemas_do_not_share_columns(migrated_engine: Engine, mirror: MirrorSchema) -> None:
    mirror.create(plain_table_info())
    _lookup(mirror)
    with mirror_schema(migrated_engine) as other:
        assert _lookup(other) is None


def test_tables_do_not_share_columns(mirror: MirrorSchema) -> None:
    mirror.create(plain_table_info())
    mirror.create(versioned_table_info())
    _lookup(mirror)
    with mirror.session() as session:
        assert "versienr" in (mirror_columns(session, versioned_table_info()) or {})
