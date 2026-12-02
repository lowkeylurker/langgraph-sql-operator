import time
from contextlib import closing
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.db.connection import connect_read_only, connect_read_write
from app.db.guardrails import validate_read_sql, validate_write_sql

DEFAULT_MAX_READ_ROWS = 100


class ReadQueryResult(BaseModel):
    sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool
    execution_ms: float


class WriteQueryResult(BaseModel):
    sql: str
    rows_affected: int
    execution_ms: float


def execute_read_query(
    db_path: Path,
    sql: str,
    *,
    max_rows: int = DEFAULT_MAX_READ_ROWS,
) -> ReadQueryResult:
    """Validate and run a read-only SELECT query over a SQLite mode=ro connection."""
    if max_rows < 1:
        raise ValueError("max_rows must be at least 1.")

    normalized_sql = validate_read_sql(sql)

    started = time.perf_counter()
    with closing(connect_read_only(db_path)) as conn:
        cursor = conn.execute(normalized_sql)
        fetched = cursor.fetchmany(max_rows + 1)
        columns = [desc[0] for desc in (cursor.description or [])]
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    truncated = len(fetched) > max_rows
    rows = [dict(row) for row in fetched[:max_rows]]

    return ReadQueryResult(
        sql=normalized_sql,
        columns=columns,
        rows=rows,
        row_count=len(rows),
        truncated=truncated,
        execution_ms=round(elapsed_ms, 2),
    )


def execute_write_query(db_path: Path, sql: str) -> WriteQueryResult:
    """Validate and execute a single DML write query inside an atomic transaction."""
    normalized_sql = validate_write_sql(sql)

    started = time.perf_counter()
    with closing(connect_read_write(db_path)) as conn:
        with conn:
            cursor = conn.execute(normalized_sql)
            rows_affected = max(cursor.rowcount, 0)
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    return WriteQueryResult(
        sql=normalized_sql,
        rows_affected=rows_affected,
        execution_ms=round(elapsed_ms, 2),
    )
