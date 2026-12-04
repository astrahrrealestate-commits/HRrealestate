"""Safe executor for validated read-only SQL queries under PostgreSQL RLS context."""

import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.logging import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class QueryExecutionResult:
    ok: bool
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    duration_ms: float
    error: str | None = None
    total_count: int = 0


def execute_readonly_query(
    engine: Engine,
    company_id: UUID,
    wrapped_sql: str,
) -> QueryExecutionResult:
    """Executes validated SQL inside a read-only transaction with company RLS context.

    Steps:
    1. Opens session.
    2. Runs `SELECT set_config('app.company_id', :cid, true);` to enforce RLS.
    3. Runs the wrapped query under read-only transaction defaults.
    4. Measures execution timing and logs audit record.
    5. Returns structured results.
    """
    start = time.perf_counter()
    try:
        with Session(engine) as session:
            # 1. Enforce per-transaction company isolation for RLS and views
            session.execute(
                text("SELECT set_config('app.company_id', :cid, true);"),
                {"cid": str(company_id)},
            )

            # 2. Enforce DB-level read-only transaction, timeout, and unprivileged role on PostgreSQL
            dialect_name = getattr(getattr(engine, "dialect", None), "name", None)
            if dialect_name == "postgresql":
                session.execute(text("SET LOCAL TRANSACTION READ ONLY;"))
                session.execute(text("SET LOCAL statement_timeout = '4000';"))
                session.execute(text("SET LOCAL ROLE estateos_readonly;"))

            # 3. Execute the pre-validated query
            cursor = session.execute(text(wrapped_sql))
            raw_cols = list(cursor.keys())
            raw_rows = cursor.fetchall()
            duration_ms = (time.perf_counter() - start) * 1000

            # 4. Extract true pre-LIMIT count (when present) and strip internal wrapper column
            formatted_rows = [dict(zip(raw_cols, row, strict=True)) for row in raw_rows]
            if "__total_count" in raw_cols:
                total_count = int(formatted_rows[0]["__total_count"]) if formatted_rows else 0
                cols = [c for c in raw_cols if c != "__total_count"]
                for row in formatted_rows:
                    row.pop("__total_count", None)
            else:
                cols = raw_cols
                total_count = len(formatted_rows)

            log.info(
                "query_agent.executed",
                company_id=str(company_id),
                rows_count=len(formatted_rows),
                total_count=total_count,
                duration_ms=round(duration_ms, 2),
                sql=wrapped_sql,
            )

            return QueryExecutionResult(
                ok=True,
                columns=cols,
                rows=formatted_rows,
                row_count=len(formatted_rows),
                duration_ms=duration_ms,
                error=None,
                total_count=total_count,
            )
    except Exception as exc:
        duration_ms = (time.perf_counter() - start) * 1000
        log.warning(
            "query_agent.execution_failed",
            company_id=str(company_id),
            error=str(exc),
            duration_ms=round(duration_ms, 2),
            sql=wrapped_sql,
        )
        return QueryExecutionResult(
            ok=False,
            columns=[],
            rows=[],
            row_count=0,
            duration_ms=duration_ms,
            error=str(exc),
        )
