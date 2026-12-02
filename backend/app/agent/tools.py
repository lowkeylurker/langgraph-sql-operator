import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool, tool

from app.db.executor import DEFAULT_MAX_READ_ROWS, execute_read_query, execute_write_query
from app.db.guardrails import SqlGuardrailError
from app.db.schema import inspect_table, list_table_names

DEFAULT_MAX_LLM_ROWS = 50


@dataclass(frozen=True)
class DbToolBundle:
    list_tables: BaseTool
    get_table_schema: BaseTool
    execute_read_sql: BaseTool
    execute_write_sql: BaseTool

    @property
    def all_tools(self) -> list[BaseTool]:
        return [
            self.list_tables,
            self.get_table_schema,
            self.execute_read_sql,
            self.execute_write_sql,
        ]

    @property
    def read_tools(self) -> list[BaseTool]:
        return [
            self.list_tables,
            self.get_table_schema,
            self.execute_read_sql,
        ]


def run_read_sql_detailed(
    db_path: Path,
    sql: str,
    *,
    max_ui_rows: int = DEFAULT_MAX_READ_ROWS,
    max_llm_rows: int = DEFAULT_MAX_LLM_ROWS,
) -> tuple[str, dict[str, Any] | None, str | None]:
    """Execute read SQL and return (llm_observation, ui_result_dict, error_message)."""
    if max_llm_rows < 1:
        raise ValueError("max_llm_rows must be >= 1.")

    try:
        result = execute_read_query(db_path, sql, max_rows=max_ui_rows)
    except (SqlGuardrailError, sqlite3.Error, FileNotFoundError, ValueError) as exc:
        err_msg = str(exc)
        observation = (
            f"SQL_ERROR: {err_msg}\n"
            "Hint: Call get_table_schema to verify exact table/column names before retrying."
        )
        return observation, None, err_msg

    ui_result = {
        "columns": result.columns,
        "rows": result.rows,
        "rowCount": result.row_count,
        "executionMs": result.execution_ms,
    }
    llm_rows = result.rows[:max_llm_rows]
    llm_payload = {
        "status": "ok",
        "sql": result.sql,
        "columns": result.columns,
        "row_count": result.row_count,
        "execution_ms": result.execution_ms,
        "truncated_for_llm": result.row_count > max_llm_rows or result.truncated,
        "rows": llm_rows,
    }
    return json.dumps(llm_payload, ensure_ascii=False), ui_result, None


def run_write_sql_detailed(db_path: Path, sql: str) -> tuple[str, str | None]:
    """Execute write DML SQL and return (llm_observation, error_message)."""
    try:
        result = execute_write_query(db_path, sql)
    except (SqlGuardrailError, sqlite3.Error, FileNotFoundError, ValueError) as exc:
        err_msg = str(exc)
        return f"SQL_WRITE_ERROR: {err_msg}", err_msg

    payload = {
        "status": "ok",
        "sql": result.sql,
        "rows_affected": result.rows_affected,
        "execution_ms": result.execution_ms,
    }
    return json.dumps(payload, ensure_ascii=False), None


def create_db_tools(
    db_path: Path,
    *,
    max_ui_rows: int = DEFAULT_MAX_READ_ROWS,
    max_llm_rows: int = DEFAULT_MAX_LLM_ROWS,
) -> DbToolBundle:
    """Create the 4 decoupled LangChain database tools bound to db_path."""

    @tool
    def list_tables() -> str:
        """List all available table names in the SQLite database."""
        try:
            tables = list_table_names(db_path)
        except (sqlite3.Error, FileNotFoundError) as exc:
            return json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False)
        return json.dumps({"tables": tables}, ensure_ascii=False)

    @tool
    def get_table_schema(table_names: list[str]) -> str:
        """Return DDL schema and 3 sample rows for each requested table name."""
        schemas: dict[str, Any] = {}
        errors: dict[str, str] = {}
        available: list[str] = []
        try:
            available = list_table_names(db_path)
        except (sqlite3.Error, FileNotFoundError) as exc:
            return json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False)

        for name in table_names:
            try:
                info = inspect_table(db_path, name, sample_limit=3)
                schemas[name] = {
                    "ddl": info.ddl,
                    "columns": [col.model_dump() for col in info.columns],
                    "sample_rows": info.sample_rows,
                }
            except (ValueError, sqlite3.Error) as exc:
                errors[name] = str(exc)

        return json.dumps(
            {
                "available_tables": available,
                "schemas": schemas,
                "errors": errors,
            },
            ensure_ascii=False,
        )

    @tool
    def execute_read_sql(sql: str) -> str:
        """Execute a single read-only SELECT (or WITH...SELECT) SQLite query."""
        observation, _, _ = run_read_sql_detailed(
            db_path,
            sql,
            max_ui_rows=max_ui_rows,
            max_llm_rows=max_llm_rows,
        )
        return observation

    @tool
    def execute_write_sql(sql: str) -> str:
        """Execute a single DML write query (INSERT, UPDATE, or DELETE) after human approval."""
        observation, _ = run_write_sql_detailed(db_path, sql)
        return observation

    return DbToolBundle(
        list_tables=list_tables,
        get_table_schema=get_table_schema,
        execute_read_sql=execute_read_sql,
        execute_write_sql=execute_write_sql,
    )
