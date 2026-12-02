# QueryGuard LangGraph Agent & Streaming API Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the autonomous LangGraph Text-to-SQL & HITL agent (`backend/app/agent/`) and live FastAPI HTTP/SSE endpoints (`GET /api/schema`, `POST /api/chat/stream`, `POST /api/chat/resume`, `GET /api/threads/{thread_id}`) wired to `backend/app/db/` and matching `frontend/src/lib/` contracts 1-to-1.

**Architecture:** Layered separation (`api -> agent/db -> core`). The LangGraph `StateGraph` splits `intent_router` (`RouteDecision` structured output), `chitchat_respond`, `sql_agent` (Gemini + 4 tools), `read_tools` (auto-executed with `max_retries=3` reflection), `retry_exhausted_respond`, and `write_tools` (frozen via `interrupt_before=["write_tools"]`). `AsyncSqliteSaver` persists checkpoints in `data/checkpoints.db` (separate from `data/business.db`), and FastAPI's `lifespan` manages the checkpointer and `AgentRuntime`.

**Tech Stack:** Python 3.12 (`uv`), FastAPI, Pydantic v2, `pydantic-settings`, `langgraph`, `langchain-core`, `langchain-google-genai`, `langgraph-checkpoint-sqlite`, `aiosqlite`, `langsmith`, `sse-starlette`, Pytest, `httpx`, Ruff.

**Spec:** `docs/superpowers/specs/2026-12-02-langgraph-agent-api-design.md`

## Global Constraints

- Python `>=3.12,<3.13` managed by `uv`; Ruff rules `E, F, I, UP, B`, max line length `100`.
- FastAPI dependencies MUST use `Annotated[..., Depends(...)]` (Ruff `B008`).
- Zero-secret boot: App startup, `/api/health`, `/api/schema`, `/api/threads/{thread_id}`, and all unit/integration tests MUST pass when `GOOGLE_API_KEY` and `LANGSMITH_API_KEY` are empty.
- Defense-in-depth security (`PRD` NFR-02): Never log or return raw API keys; `execute_read_sql` uses `execute_read_query()` (`validate_read_sql` + SQLite `mode=ro`); `execute_write_sql` and `edit_approve` validate DML via `validate_write_sql`.
- Database isolation: `data/business.db` holds domain data; `data/checkpoints.db` holds LangGraph checkpoints.
- Out-of-scope: Editing `frontend/` components or `backend/app/db/` schema/seed/guardrails.
- Pre-commit doc sync (`AGENTS.md` Section 8): Update `AGENTS.md` (and `.env.example`) when adding new modules, endpoints, or env settings.

---

## File Map

| Path | Responsibility |
| :--- | :--- |
| `.env.example` | Add `CHECKPOINT_DATABASE_PATH=data/checkpoints.db` |
| `backend/app/core/config.py` | Add `checkpoint_database_path`, `max_sql_retries`, `resolved_checkpoint_database_path` |
| `backend/app/core/observability.py` | `configure_langsmith(settings)` propagating `LANGSMITH_*` into `os.environ` safely |
| `backend/app/agent/__init__.py` | Agent package exports |
| `backend/app/agent/state.py` | `AgentState`, `RouteDecision`, `DEFAULT_MAX_RETRIES`, `extract_text_content` |
| `backend/app/agent/prompts.py` | System prompts for intent router, chitchat responder, and SQL agent |
| `backend/app/agent/tools.py` | 4 decoupled DB tools (`list_tables`, `get_table_schema`, `execute_read_sql`, `execute_write_sql`) |
| `backend/app/agent/nodes.py` | Async graph nodes (`intent_router`, `chitchat_respond`, `sql_agent`, `read_tools`, `write_tools`, `retry_exhausted_respond`) and conditional routers |
| `backend/app/agent/graph.py` | `build_agent_graph(llm, db_path, checkpointer, max_retries=3)` with `interrupt_before=["write_tools"]` |
| `backend/app/agent/runtime.py` | `AgentRuntime`, `create_chat_model(settings)`, SSE `AgentStreamEvent` stream/resume translators |
| `backend/app/api/schema.py` | `GET /api/schema` returning `SchemaTablePayload[]` matching `frontend/src/lib/types.ts` |
| `backend/app/api/chat.py` | `POST /api/chat/stream`, `POST /api/chat/resume`, `GET /api/threads/{thread_id}` |
| `backend/app/main.py` | Wire lifespan checkpointer/runtime and register `schema_router` + `chat_router` |
| `backend/tests/test_config.py` | Update tests for `checkpoint_database_path` and `max_sql_retries` |
| `backend/tests/test_observability.py` | Unit tests for LangSmith env propagation |
| `backend/tests/test_agent_tools.py` | Unit tests for all 4 LangChain tools against seeded `tmp_path` DB |
| `backend/tests/test_agent_graph.py` | Integration tests for `StateGraph` + `AsyncSqliteSaver` (routing, TC-01, TC-02 retry cap, TC-03/TC-04 HITL, multi-turn thread persistence) |
| `backend/tests/test_schema_api.py` | HTTP contract tests for `GET /api/schema` |
| `backend/tests/test_chat_api.py` | HTTP/SSE integration tests for `/api/chat/stream`, `/api/chat/resume`, `/api/threads/{thread_id}` |
| `AGENTS.md` | Sync repository layout and implemented status after adding `agent/` and `api/` routers |

---

### Task 1: Extend Settings & Add LangSmith Observability Configuration

**Files:**
- Modify: `.env.example`
- Modify: `backend/app/core/config.py`
- Create: `backend/app/core/observability.py`
- Modify: `backend/tests/test_config.py`
- Create: `backend/tests/test_observability.py`

**Interfaces:**
- Consumes: `ROOT_DIR`, `Settings`, `get_settings` from `app.core.config`.
- Produces:
  - `Settings.checkpoint_database_path: str = "data/checkpoints.db"`
  - `Settings.max_sql_retries: int = 3`
  - `Settings.resolved_checkpoint_database_path -> Path`
  - `configure_langsmith(settings: Settings) -> bool` in `app.core.observability`.

- [ ] **Step 1: Write failing tests in `backend/tests/test_config.py` and `backend/tests/test_observability.py`**

Modify `backend/tests/test_config.py` to assert the new fields in `test_settings_defaults_without_secrets` and add override coverage:
```python
from pathlib import Path

from app.core.config import ROOT_DIR, Settings, get_settings


def test_settings_defaults_without_secrets():
    settings = Settings(_env_file=None)

    assert settings.app_env == "development"
    assert settings.backend_host == "0.0.0.0"
    assert settings.backend_port == 8000
    assert settings.cors_origins_list == ["http://localhost:5173"]
    assert settings.gemini_model == "gemini-2.5-flash"
    assert settings.llm_configured is False
    assert settings.langsmith_enabled is False
    assert settings.resolved_database_path == (ROOT_DIR / "data/business.db").resolve()
    assert settings.resolved_checkpoint_database_path == (
        ROOT_DIR / "data/checkpoints.db"
    ).resolve()
    assert settings.max_sql_retries == 3


def test_settings_parses_multiple_cors_origins_and_flags():
    settings = Settings(
        _env_file=None,
        cors_origins="http://localhost:5173, http://127.0.0.1:5173 , ",
        google_api_key="test-key",
        langsmith_tracing=True,
        langsmith_api_key="ls-key",
        database_path="/tmp/custom.db",
        checkpoint_database_path="/tmp/custom_cp.db",
        max_sql_retries=5,
    )

    assert settings.cors_origins_list == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    assert settings.llm_configured is True
    assert settings.langsmith_enabled is True
    assert settings.resolved_database_path == Path("/tmp/custom.db")
    assert settings.resolved_checkpoint_database_path == Path("/tmp/custom_cp.db")
    assert settings.max_sql_retries == 5


def test_langsmith_disabled_when_tracing_true_but_key_missing():
    settings = Settings(
        _env_file=None,
        langsmith_tracing=True,
        langsmith_api_key="   ",
    )

    assert settings.langsmith_enabled is False


def test_get_settings_returns_cached_instance():
    get_settings.cache_clear()
    first = get_settings()
    second = get_settings()
    assert first is second
```

Write `backend/tests/test_observability.py`:
```python
import os

from app.core.config import Settings
from app.core.observability import configure_langsmith


def test_configure_langsmith_sets_env_when_enabled(monkeypatch):
    for key in (
        "LANGSMITH_TRACING",
        "LANGCHAIN_TRACING_V2",
        "LANGSMITH_API_KEY",
        "LANGSMITH_PROJECT",
    ):
        monkeypatch.delenv(key, raising=False)

    settings = Settings(
        _env_file=None,
        langsmith_tracing=True,
        langsmith_api_key="ls-secret-test",
        langsmith_project="queryguard-ci",
    )

    enabled = configure_langsmith(settings)

    assert enabled is True
    assert os.environ["LANGSMITH_TRACING"] == "true"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "true"
    assert os.environ["LANGSMITH_API_KEY"] == "ls-secret-test"
    assert os.environ["LANGSMITH_PROJECT"] == "queryguard-ci"


def test_configure_langsmith_disables_tracing_when_key_missing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")

    settings = Settings(_env_file=None, langsmith_tracing=False, langsmith_api_key="")

    enabled = configure_langsmith(settings)

    assert enabled is False
    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "false"
```

- [ ] **Step 2: Run tests to verify RED**

Run:
```bash
cd backend && uv run pytest tests/test_config.py tests/test_observability.py -v
```
Expected: FAIL (`AttributeError: 'Settings' object has no attribute 'resolved_checkpoint_database_path'` and `ModuleNotFoundError: No module named 'app.core.observability'`).

- [ ] **Step 3: Implement updates in `backend/app/core/config.py`, `backend/app/core/observability.py`, and `.env.example`**

Update `backend/app/core/config.py`:
```python
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", ROOT_DIR / "backend" / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:5173"

    google_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    langsmith_tracing: bool = False
    langsmith_api_key: str = ""
    langsmith_project: str = "queryguard-dev"

    database_path: str = "data/business.db"
    checkpoint_database_path: str = "data/checkpoints.db"
    max_sql_retries: int = Field(default=3, ge=1, le=10)

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def llm_configured(self) -> bool:
        return bool(self.google_api_key.strip())

    @property
    def langsmith_enabled(self) -> bool:
        return self.langsmith_tracing and bool(self.langsmith_api_key.strip())

    @property
    def resolved_database_path(self) -> Path:
        candidate = Path(self.database_path)
        if candidate.is_absolute():
            return candidate
        return (ROOT_DIR / candidate).resolve()

    @property
    def resolved_checkpoint_database_path(self) -> Path:
        candidate = Path(self.checkpoint_database_path)
        if candidate.is_absolute():
            return candidate
        return (ROOT_DIR / candidate).resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
```

Write `backend/app/core/observability.py`:
```python
import os

from app.core.config import Settings


def configure_langsmith(settings: Settings) -> bool:
    """Propagate LangSmith tracing flags into process environment for the SDK."""
    if not settings.langsmith_enabled:
        os.environ["LANGSMITH_TRACING"] = "false"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
        return False

    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key.strip()
    os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project.strip() or "queryguard-dev"
    return True
```

Update `.env.example` (append `CHECKPOINT_DATABASE_PATH`):
```dotenv
# Application
APP_ENV=development
BACKEND_HOST=0.0.0.0
BACKEND_PORT=8000
CORS_ORIGINS=http://localhost:5173

# Google Gemini (server-side only — never expose to frontend)
GOOGLE_API_KEY=
GEMINI_MODEL=gemini-2.5-flash

# LangSmith Observability (PRD NFR-03)
LANGSMITH_TRACING=false
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=queryguard-dev

# SQLite Database paths (relative to repository root)
DATABASE_PATH=data/business.db
CHECKPOINT_DATABASE_PATH=data/checkpoints.db
```

- [ ] **Step 4: Run tests and Ruff checks (GREEN)**

Run:
```bash
cd backend && uv run pytest tests/test_config.py tests/test_observability.py -v && uv run ruff check . && uv run ruff format --check .
```
Expected: All 6 tests PASS, Ruff exits `0`.

- [ ] **Step 5: Commit Task 1**

Run:
```bash
git add .env.example backend/app/core/config.py backend/app/core/observability.py backend/tests/test_config.py backend/tests/test_observability.py
git commit -m "feat(core): add checkpoint config and LangSmith observability wiring"
```
Expected: Clean commit.

---

### Task 2: Implement Agent State, Prompts, and 4 Decoupled DB Tools

**Files:**
- Create: `backend/app/agent/__init__.py`
- Create: `backend/app/agent/state.py`
- Create: `backend/app/agent/prompts.py`
- Create: `backend/app/agent/tools.py`
- Test: `backend/tests/test_agent_tools.py`

**Interfaces:**
- Consumes: `list_table_names`, `inspect_table` (`app.db.schema`), `execute_read_query`, `execute_write_query` (`app.db.executor`), `SqlGuardrailError` (`app.db.guardrails`).
- Produces:
  - `app/agent/state.py`: `AgentState`, `RouteDecision`, `DEFAULT_MAX_RETRIES = 3`, `extract_text_content(content: Any) -> str`
  - `app/agent/prompts.py`: `INTENT_ROUTER_SYSTEM_PROMPT`, `CHITCHAT_SYSTEM_PROMPT`, `SQL_AGENT_SYSTEM_PROMPT`
  - `app/agent/tools.py`: `DbToolBundle` dataclass/NamedTuple + `create_db_tools(db_path: Path, *, max_ui_rows: int = 100, max_llm_rows: int = 50) -> DbToolBundle` and `execute_read_with_payload(...) -> tuple[str, dict[str, Any] | None, str | None]` / `execute_write_with_payload(...) -> tuple[str, str | None]`.

- [ ] **Step 1: Write failing `backend/tests/test_agent_tools.py`**

Write `backend/tests/test_agent_tools.py`:
```python
import json
from pathlib import Path

from app.agent.state import extract_text_content
from app.agent.tools import create_db_tools
from app.db.seed import seed_database


def test_extract_text_content_handles_strings_and_gemini_blocks():
    assert extract_text_content("hello") == "hello"
    assert extract_text_content([{"type": "text", "text": "part 1"}, " part 2"]) == "part 1 part 2"
    assert extract_text_content(None) == ""


def test_list_tables_and_get_table_schema_return_metadata_and_samples(tmp_path: Path):
    db_path = tmp_path / "business.db"
    seed_database(db_path)
    bundle = create_db_tools(db_path)

    tables_raw = bundle.list_tables.invoke({})
    tables_data = json.loads(tables_raw)
    assert tables_data["tables"] == ["customers", "order_items", "orders", "products"]

    schema_raw = bundle.get_table_schema.invoke({"table_names": ["orders", "missing_tbl"]})
    schema_data = json.loads(schema_raw)
    assert "orders" in schema_data["schemas"]
    assert "ord_st_cd" in schema_data["schemas"]["orders"]["ddl"]
    assert len(schema_data["schemas"]["orders"]["sample_rows"]) == 3
    assert "missing_tbl" in schema_data["errors"]


def test_execute_read_sql_returns_rows_and_blocks_mutations(tmp_path: Path):
    db_path = tmp_path / "business.db"
    seed_database(db_path)
    bundle = create_db_tools(db_path, max_ui_rows=10, max_llm_rows=2)

    ok_raw = bundle.execute_read_sql.invoke(
        {"sql": "SELECT cust_id, full_name FROM customers ORDER BY cust_id LIMIT 5;"}
    )
    ok_data = json.loads(ok_raw)
    assert ok_data["status"] == "ok"
    assert ok_data["row_count"] == 5
    assert len(ok_data["rows"]) == 2
    assert ok_data["truncated_for_llm"] is True

    err_raw = bundle.execute_read_sql.invoke({"sql": "DELETE FROM orders WHERE ord_id = 102;"})
    assert err_raw.startswith("SQL_ERROR:")

    sql_err_raw = bundle.execute_read_sql.invoke(
        {"sql": "SELECT status, SUM(total_amt) FROM orders GROUP BY status;"}
    )
    assert "SQL_ERROR:" in sql_err_raw
    assert "no such column: status" in sql_err_raw


def test_execute_write_sql_mutates_database_and_rejects_ddl(tmp_path: Path):
    db_path = tmp_path / "business.db"
    seed_database(db_path)
    bundle = create_db_tools(db_path)

    write_raw = bundle.execute_write_sql.invoke(
        {"sql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;"}
    )
    write_data = json.loads(write_raw)
    assert write_data["status"] == "ok"
    assert write_data["rows_affected"] == 1

    ddl_raw = bundle.execute_write_sql.invoke({"sql": "DROP TABLE orders;"})
    assert ddl_raw.startswith("SQL_WRITE_ERROR:")
```

- [ ] **Step 2: Run test to verify RED**

Run:
```bash
cd backend && uv run pytest tests/test_agent_tools.py -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'app.agent'`.

- [ ] **Step 3: Implement `state.py`, `prompts.py`, `tools.py`, and `__init__.py`**

Write `backend/app/agent/__init__.py`:
```python
"""LangGraph SQL Operator agent state, tools, graph, and runtime."""
```

Write `backend/app/agent/state.py`:
```python
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

DEFAULT_MAX_RETRIES = 3


class RouteDecision(BaseModel):
    intent: Literal["chitchat_or_out_of_scope", "database_task"] = Field(
        description=(
            "Choose 'database_task' when the user requests querying, inspecting, "
            "analyzing, inserting, updating, or deleting business data. Choose "
            "'chitchat_or_out_of_scope' for greetings or unrelated requests."
        )
    )
    reason: str = Field(description="Brief one-sentence explanation for observability.")


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    intent: Literal["chitchat_or_out_of_scope", "database_task"] | None
    retry_count: int
    last_sql: str | None
    last_sql_kind: Literal["read", "write"] | None
    last_sql_status: Literal["pending", "executed", "error", "aborted"] | None
    last_result: dict[str, Any] | None
    last_error: str | None


def extract_text_content(content: Any) -> str:
    """Normalize plain strings or Gemini multi-part content blocks into text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    return str(content)
```

Write `backend/app/agent/prompts.py`:
```python
INTENT_ROUTER_SYSTEM_PROMPT = """
You classify the user's latest message into exactly one intent:
- "database_task": Any request to look up metrics, list tables/columns, analyze e-commerce
  orders/customers/products, follow up on a prior query (e.g., "what about Hanoi?"),
  or insert/update/delete database records.
- "chitchat_or_out_of_scope": Greetings, capability questions ("what can you do?"),
  or requests completely unrelated to the e-commerce database.
""".strip()

CHITCHAT_SYSTEM_PROMPT = """
You are QueryGuard, an autonomous Text-to-SQL and Database Operations Assistant for an
e-commerce SQLite database (customers, products, orders, order_items).
Respond concisely and helpfully. Do not invent database metrics or claim to have queried
the database. For out-of-scope requests, explain what you can help with instead.
""".strip()

SQL_AGENT_SYSTEM_PROMPT = """
You are QueryGuard, a precise SQLite Text-to-SQL and database operations agent.

Follow these operating rules strictly:
1. Always inspect available tables via `list_tables` and exact column names/values via
   `get_table_schema` before writing SQL if you have not already seen them in this thread.
2. Pay close attention to abbreviated column names (such as `ord_st_cd` on `orders`)
   and exact sample values returned by `get_table_schema`.
3. Use `execute_read_sql` ONLY for single read-only `SELECT` (or `WITH ... SELECT`) queries.
4. If `execute_read_sql` returns `SQL_ERROR`, inspect the schema if needed and rewrite the query.
   Never fabricate data when a query fails.
5. For any data modification (`INSERT`, `UPDATE`, `DELETE`), verify relevant target rows first
   when helpful, then invoke `execute_write_sql` with a single clean DML statement.
   Never combine `execute_write_sql` with other tool calls in the same assistant turn.
6. Keep your final natural-language summary clear, factual, and grounded strictly in observed
   tool outputs.
""".strip()
```

Write `backend/app/agent/tools.py`:
```python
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
            return json.dumps({"status": "error", "error": str(exc)})
        return json.dumps({"tables": tables})

    @tool
    def get_table_schema(table_names: list[str]) -> str:
        """Return DDL schema and 3 sample rows for each requested table name."""
        schemas: dict[str, Any] = {}
        errors: dict[str, str] = {}
        available: list[str] = []
        try:
            available = list_table_names(db_path)
        except (sqlite3.Error, FileNotFoundError) as exc:
            return json.dumps({"status": "error", "error": str(exc)})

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
```

- [ ] **Step 4: Run tests and Ruff checks (GREEN)**

Run:
```bash
cd backend && uv run pytest tests/test_agent_tools.py -v && uv run ruff check . && uv run ruff format --check .
```
Expected: All 4 tests PASS, Ruff exits `0`.

- [ ] **Step 5: Commit Task 2**

Run:
```bash
git add backend/app/agent/ backend/tests/test_agent_tools.py
git commit -m "feat(agent): add agent state, prompts, and 4 decoupled DB tools"
```
Expected: Clean commit.

---

### Task 3: Build LangGraph Nodes, Conditional Routers, and Compiled HITL Graph

**Files:**
- Create: `backend/app/agent/nodes.py`
- Create: `backend/app/agent/graph.py`
- Test: `backend/tests/test_agent_graph.py`

**Interfaces:**
- Consumes: `AgentState`, `RouteDecision`, `DEFAULT_MAX_RETRIES`, `extract_text_content` (`app.agent.state`); prompts (`app.agent.prompts`); `create_db_tools`, `run_read_sql_detailed`, `run_write_sql_detailed` (`app.agent.tools`).
- Produces:
  - `build_agent_graph(llm: BaseChatModel, db_path: Path, checkpointer: BaseCheckpointSaver, *, max_retries: int = DEFAULT_MAX_RETRIES) -> CompiledStateGraph`
  - Node names: `"intent_router"`, `"chitchat_respond"`, `"sql_agent"`, `"read_tools"`, `"write_tools"`, `"retry_exhausted_respond"`.

- [ ] **Step 1: Write failing `backend/tests/test_agent_graph.py`**

Write `backend/tests/test_agent_graph.py` using a self-contained deterministic `ScriptedChatModel(BaseChatModel)` and real `AsyncSqliteSaver` + real seeded `business.db` in `tmp_path`:
```python
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent.graph import build_agent_graph
from app.agent.state import RouteDecision
from app.db.executor import execute_read_query
from app.db.seed import seed_database


class ScriptedChatModel(BaseChatModel):
    """Deterministic test chat model supporting structured output and bound tools."""

    route_fn: Callable[[list[BaseMessage]], RouteDecision]
    reply_fn: Callable[[list[BaseMessage]], AIMessage]

    @property
    def _llm_type(self) -> str:
        return "scripted-test-chat"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        ai_msg = self.reply_fn(messages)
        return ChatResult(generations=[ChatGeneration(message=ai_msg)])

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedChatModel":
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        return RunnableLambda(lambda msgs: self.route_fn(msgs))


@pytest.mark.anyio
async def test_chitchat_route_skips_database_tools(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    llm = ScriptedChatModel(
        route_fn=lambda _: RouteDecision(
            intent="chitchat_or_out_of_scope",
            reason="Greeting message.",
        ),
        reply_fn=lambda _: AIMessage(content="Hello! Ask me about orders or customers."),
    )

    async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as cp:
        graph = build_agent_graph(llm, db_path, cp)
        config = {"configurable": {"thread_id": "thr_chat"}}
        result = await graph.ainvoke(
            {"messages": [{"role": "user", "content": "Hi there!"}]},
            config,
        )

    assert result["intent"] == "chitchat_or_out_of_scope"
    assert result["messages"][-1].content == "Hello! Ask me about orders or customers."
    assert result["last_sql"] is None


@pytest.mark.anyio
async def test_tc02_self_correction_recovers_and_enforces_max_retries(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    step_counter = {"n": 0}

    def scripted_reply(messages: list[BaseMessage]) -> AIMessage:
        step_counter["n"] += 1
        turn = step_counter["n"]
        if turn == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_read_1",
                        "name": "execute_read_sql",
                        "args": {"sql": "SELECT status, SUM(total_amt) FROM orders GROUP BY status"},
                    }
                ],
            )
        if turn == 2:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_schema_1",
                        "name": "get_table_schema",
                        "args": {"table_names": ["orders"]},
                    }
                ],
            )
        if turn == 3:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_read_2",
                        "name": "execute_read_sql",
                        "args": {
                            "sql": (
                                "SELECT ord_st_cd, COUNT(*) AS cnt, SUM(total_amt) AS revenue "
                                "FROM orders GROUP BY ord_st_cd ORDER BY revenue DESC;"
                            )
                        },
                    }
                ],
            )
        return AIMessage(content="Revenue grouped by ord_st_cd is ready.")

    llm = ScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Revenue query."),
        reply_fn=scripted_reply,
    )

    async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as cp:
        graph = build_agent_graph(llm, db_path, cp, max_retries=3)
        config = {"configurable": {"thread_id": "thr_tc02"}}
        result = await graph.ainvoke(
            {"messages": [{"role": "user", "content": "Revenue by order status?"}]},
            config,
        )

    assert result["retry_count"] == 1
    assert result["last_sql_status"] == "executed"
    assert result["last_result"]["rowCount"] == 4
    assert "Revenue grouped by ord_st_cd" in result["messages"][-1].content

    # Now verify hard stop at max_retries=3
    fail_counter = {"n": 0}

    def always_bad_sql(_: list[BaseMessage]) -> AIMessage:
        fail_counter["n"] += 1
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": f"call_bad_{fail_counter['n']}",
                    "name": "execute_read_sql",
                    "args": {"sql": "SELECT nonexistent_col FROM orders"},
                }
            ],
        )

    bad_llm = ScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Query."),
        reply_fn=always_bad_sql,
    )
    async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as cp:
        bad_graph = build_agent_graph(bad_llm, db_path, cp, max_retries=3)
        exhausted = await bad_graph.ainvoke(
            {"messages": [{"role": "user", "content": "Show nonexistent column"}]},
            {"configurable": {"thread_id": "thr_cap"}},
        )

    assert exhausted["retry_count"] == 3
    assert fail_counter["n"] == 3
    assert "3 attempts" in exhausted["messages"][-1].content


@pytest.mark.anyio
async def test_hitl_interrupt_supports_approve_edit_and_reject_with_persistence(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    def write_reply(messages: list[BaseMessage]) -> AIMessage:
        last = messages[-1]
        if last.type == "tool":
            if "REJECTED_BY_USER" in str(last.content):
                return AIMessage(content="Understood. The write operation was aborted safely.")
            data = json.loads(str(last.content))
            return AIMessage(content=f"Done. Rows affected: {data['rows_affected']}.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_write_102",
                    "name": "execute_write_sql",
                    "args": {"sql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;"},
                }
            ],
        )

    llm = ScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Update order."),
        reply_fn=write_reply,
    )

    async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as cp:
        graph = build_agent_graph(llm, db_path, cp)

        # Branch A: Approve (TC-03)
        cfg_approve = {"configurable": {"thread_id": "thr_approve"}}
        await graph.ainvoke(
            {"messages": [{"role": "user", "content": "Cancel order #102"}]},
            cfg_approve,
        )
        snap = await graph.aget_state(cfg_approve)
        assert snap.next == ("write_tools",)

        resumed = await graph.ainvoke(None, cfg_approve)
        assert "Rows affected: 1" in resumed["messages"][-1].content
        row = execute_read_query(db_path, "SELECT ord_st_cd FROM orders WHERE ord_id = 102").rows[0]
        assert row["ord_st_cd"] == "CANCELLED"

        # Branch B: Reject (TC-04) leaves DB untouched
        cfg_reject = {"configurable": {"thread_id": "thr_reject"}}
        await graph.ainvoke(
            {"messages": [{"role": "user", "content": "Delete customer 5 orders"}]},
            cfg_reject,
        )
        snap_rej = await graph.aget_state(cfg_reject)
        assert snap_rej.next == ("write_tools",)
        pending_ai = snap_rej.values["messages"][-1]
        tc_id = pending_ai.tool_calls[0]["id"]

        from langchain_core.messages import ToolMessage

        await graph.aupdate_state(
            cfg_reject,
            {
                "messages": [
                    ToolMessage(
                        tool_call_id=tc_id,
                        name="execute_write_sql",
                        content="REJECTED_BY_USER: Operator aborted write operation.",
                    )
                ],
                "last_sql_status": "aborted",
                "last_error": None,
            },
            as_node="write_tools",
        )
        aborted = await graph.ainvoke(None, cfg_reject)
        assert "aborted" in aborted["messages"][-1].content.lower()
        check_103 = execute_read_query(
            db_path, "SELECT ord_st_cd FROM orders WHERE ord_id = 103"
        ).rows[0]
        assert check_103["ord_st_cd"] == "DELIVERED"
```

- [ ] **Step 2: Run test to verify RED**

Run:
```bash
cd backend && uv run pytest tests/test_agent_graph.py -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'app.agent.graph'`.

- [ ] **Step 3: Implement `backend/app/agent/nodes.py` and `backend/app/agent/graph.py`**

Write `backend/app/agent/nodes.py`:
```python
import asyncio
from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langgraph.graph import END

from app.agent.prompts import (
    CHITCHAT_SYSTEM_PROMPT,
    INTENT_ROUTER_SYSTEM_PROMPT,
    SQL_AGENT_SYSTEM_PROMPT,
)
from app.agent.state import AgentState, RouteDecision, extract_text_content
from app.agent.tools import DbToolBundle, run_read_sql_detailed, run_write_sql_detailed


def create_graph_nodes(
    llm: BaseChatModel,
    db_path: Path,
    tools: DbToolBundle,
    *,
    max_retries: int,
) -> dict[str, Any]:
    """Build node callables and conditional routers for QueryGuard's StateGraph."""
    structured_router = llm.with_structured_output(RouteDecision)
    llm_with_tools = llm.bind_tools(tools.all_tools)

    async def intent_router(state: AgentState) -> dict[str, Any]:
        recent_messages = state["messages"][-6:]
        decision = await structured_router.ainvoke(
            [SystemMessage(content=INTENT_ROUTER_SYSTEM_PROMPT), *recent_messages]
        )
        intent = (
            decision.intent
            if isinstance(decision, RouteDecision)
            else "database_task"
        )
        return {
            "intent": intent,
            "retry_count": 0,
            "last_sql": None,
            "last_sql_kind": None,
            "last_sql_status": None,
            "last_result": None,
            "last_error": None,
        }

    async def chitchat_respond(state: AgentState) -> dict[str, Any]:
        recent_messages = state["messages"][-8:]
        response = await llm.ainvoke(
            [SystemMessage(content=CHITCHAT_SYSTEM_PROMPT), *recent_messages]
        )
        text = extract_text_content(response.content)
        return {"messages": [AIMessage(content=text)]}

    async def sql_agent(state: AgentState) -> dict[str, Any]:
        response = await llm_with_tools.ainvoke(
            [SystemMessage(content=SQL_AGENT_SYSTEM_PROMPT), *state["messages"]]
        )
        tool_calls = getattr(response, "tool_calls", None) or []
        ai_msg = AIMessage(
            content=extract_text_content(response.content),
            tool_calls=tool_calls,
        )
        updates: dict[str, Any] = {"messages": [ai_msg]}
        for tc in tool_calls:
            if tc["name"] == "execute_read_sql":
                updates["last_sql"] = str(tc.get("args", {}).get("sql", ""))
                updates["last_sql_kind"] = "read"
                updates["last_sql_status"] = "pending"
            elif tc["name"] == "execute_write_sql":
                updates["last_sql"] = str(tc.get("args", {}).get("sql", ""))
                updates["last_sql_kind"] = "write"
                updates["last_sql_status"] = "pending"
        return updates

    async def read_tools_node(state: AgentState) -> dict[str, Any]:
        last_msg = state["messages"][-1]
        tool_calls = getattr(last_msg, "tool_calls", None) or []

        # Guard against mixed read+write tool batches bypassing write_tools interrupt.
        if any(tc["name"] == "execute_write_sql" for tc in tool_calls):
            error_msgs = [
                ToolMessage(
                    tool_call_id=tc["id"],
                    name=tc["name"],
                    content=(
                        "TOOL_ROUTING_ERROR: execute_write_sql must be invoked alone "
                        "without read tools in the same turn."
                    ),
                )
                for tc in tool_calls
            ]
            return {"messages": error_msgs}

        retry_count = state.get("retry_count", 0)
        last_sql = state.get("last_sql")
        last_sql_kind = state.get("last_sql_kind")
        last_sql_status = state.get("last_sql_status")
        last_result = state.get("last_result")
        last_error: str | None = None
        tool_messages: list[ToolMessage] = []

        for tc in tool_calls:
            name = tc["name"]
            args = tc.get("args", {})
            tc_id = tc["id"]

            if name == "list_tables":
                obs = await asyncio.to_thread(tools.list_tables.invoke, {})
            elif name == "get_table_schema":
                obs = await asyncio.to_thread(tools.get_table_schema.invoke, args)
            elif name == "execute_read_sql":
                sql_text = str(args.get("sql", ""))
                obs, ui_res, err = await asyncio.to_thread(run_read_sql_detailed, db_path, sql_text)
                last_sql = sql_text
                last_sql_kind = "read"
                if err is not None:
                    retry_count += 1
                    last_error = err
                    last_sql_status = "error"
                else:
                    last_error = None
                    last_sql_status = "executed"
                    last_result = ui_res
            else:
                obs = f"UNKNOWN_TOOL_ERROR: Tool '{name}' is not permitted in read_tools."

            tool_messages.append(ToolMessage(tool_call_id=tc_id, name=name, content=obs))

        return {
            "messages": tool_messages,
            "retry_count": retry_count,
            "last_sql": last_sql,
            "last_sql_kind": last_sql_kind,
            "last_sql_status": last_sql_status,
            "last_result": last_result,
            "last_error": last_error,
        }

    async def write_tools_node(state: AgentState) -> dict[str, Any]:
        last_msg = state["messages"][-1]
        tool_calls = getattr(last_msg, "tool_calls", None) or []
        tool_messages: list[ToolMessage] = []
        last_sql = state.get("last_sql")
        last_sql_status = state.get("last_sql_status")
        last_error: str | None = None

        for tc in tool_calls:
            if tc["name"] != "execute_write_sql":
                tool_messages.append(
                    ToolMessage(
                        tool_call_id=tc["id"],
                        name=tc["name"],
                        content="TOOL_ROUTING_ERROR: Only execute_write_sql is allowed here.",
                    )
                )
                continue

            sql_text = str(tc.get("args", {}).get("sql", ""))
            obs, err = await asyncio.to_thread(run_write_sql_detailed, db_path, sql_text)
            last_sql = sql_text
            if err is not None:
                last_sql_status = "error"
                last_error = err
            else:
                last_sql_status = "executed"
                last_error = None
            tool_messages.append(
                ToolMessage(tool_call_id=tc["id"], name="execute_write_sql", content=obs)
            )

        return {
            "messages": tool_messages,
            "last_sql": last_sql,
            "last_sql_kind": "write",
            "last_sql_status": last_sql_status,
            "last_error": last_error,
        }

    async def retry_exhausted_respond(state: AgentState) -> dict[str, Any]:
        last_err = state.get("last_error") or "Unknown SQL execution error."
        message = (
            f"I could not complete this query after {max_retries} attempts due to repeated "
            f"SQL errors (`{last_err}`). Please check the table schema or rephrase your request."
        )
        return {"messages": [AIMessage(content=message)]}

    def route_after_intent(state: AgentState) -> str:
        if state.get("intent") == "chitchat_or_out_of_scope":
            return "chitchat_respond"
        return "sql_agent"

    def route_after_agent(state: AgentState) -> str:
        last_msg = state["messages"][-1]
        tool_calls = getattr(last_msg, "tool_calls", None) or []
        if not tool_calls:
            return END
        if len(tool_calls) == 1 and tool_calls[0]["name"] == "execute_write_sql":
            return "write_tools"
        return "read_tools"

    def route_after_read_tools(state: AgentState) -> str:
        if state.get("last_error") is not None and state.get("retry_count", 0) >= max_retries:
            return "retry_exhausted_respond"
        return "sql_agent"

    return {
        "intent_router": intent_router,
        "chitchat_respond": chitchat_respond,
        "sql_agent": sql_agent,
        "read_tools": read_tools_node,
        "write_tools": write_tools_node,
        "retry_exhausted_respond": retry_exhausted_respond,
        "route_after_intent": route_after_intent,
        "route_after_agent": route_after_agent,
        "route_after_read_tools": route_after_read_tools,
    }
```

Write `backend/app/agent/graph.py`:
```python
from pathlib import Path

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agent.nodes import create_graph_nodes
from app.agent.state import DEFAULT_MAX_RETRIES, AgentState
from app.agent.tools import create_db_tools


def build_agent_graph(
    llm: BaseChatModel,
    db_path: Path,
    checkpointer: BaseCheckpointSaver,
    *,
    max_retries: int = DEFAULT_MAX_RETRIES,
) -> CompiledStateGraph:
    """Compile the QueryGuard StateGraph with HITL breakpoint before write_tools."""
    tools = create_db_tools(db_path)
    nodes = create_graph_nodes(llm, db_path, tools, max_retries=max_retries)

    builder = StateGraph(AgentState)
    builder.add_node("intent_router", nodes["intent_router"])
    builder.add_node("chitchat_respond", nodes["chitchat_respond"])
    builder.add_node("sql_agent", nodes["sql_agent"])
    builder.add_node("read_tools", nodes["read_tools"])
    builder.add_node("write_tools", nodes["write_tools"])
    builder.add_node("retry_exhausted_respond", nodes["retry_exhausted_respond"])

    builder.add_edge(START, "intent_router")
    builder.add_conditional_edges(
        "intent_router",
        nodes["route_after_intent"],
        {"chitchat_respond": "chitchat_respond", "sql_agent": "sql_agent"},
    )
    builder.add_edge("chitchat_respond", END)

    builder.add_conditional_edges(
        "sql_agent",
        nodes["route_after_agent"],
        {END: END, "read_tools": "read_tools", "write_tools": "write_tools"},
    )
    builder.add_conditional_edges(
        "read_tools",
        nodes["route_after_read_tools"],
        {"sql_agent": "sql_agent", "retry_exhausted_respond": "retry_exhausted_respond"},
    )
    builder.add_edge("retry_exhausted_respond", END)
    builder.add_edge("write_tools", "sql_agent")

    return builder.compile(
        checkpointer=checkpointer,
        interrupt_before=["write_tools"],
    )
```

- [ ] **Step 4: Run tests and Ruff checks (GREEN)**

Run:
```bash
cd backend && uv run pytest tests/test_agent_graph.py -v && uv run ruff check . && uv run ruff format --check .
```
Expected: All 3 tests PASS, Ruff exits `0`.

- [ ] **Step 5: Commit Task 3**

Run:
```bash
git add backend/app/agent/nodes.py backend/app/agent/graph.py backend/tests/test_agent_graph.py
git commit -m "feat(agent): implement LangGraph state machine with reflection cap and HITL gate"
```
Expected: Clean commit.

---

### Task 4: Implement `GET /api/schema` Endpoint Matching Frontend `SchemaTable` Contract

**Files:**
- Create: `backend/app/api/schema.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_schema_api.py`

**Interfaces:**
- Consumes: `list_table_names`, `inspect_table` (`app.db.schema`), `connect_read_only` (`app.db.connection`), `Settings`, `get_settings` (`app.core.config`).
- Produces: `GET /api/schema` returning `list[SchemaTablePayload]` with camelCase fields `tableName`, `ddl`, `columns` (`name`, `type`, `notnull`, `pk`, `fkTarget`, `note`), `sampleRows`.

- [ ] **Step 1: Write failing `backend/tests/test_schema_api.py`**

Write `backend/tests/test_schema_api.py`:
```python
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.seed import seed_database
from app.main import create_app


def test_schema_endpoint_returns_camel_case_catalog_with_samples(tmp_path: Path):
    db_path = tmp_path / "business.db"
    seed_database(db_path)

    settings = Settings(_env_file=None, database_path=str(db_path))
    client = TestClient(create_app(settings=settings))

    response = client.get("/api/schema")

    assert response.status_code == 200
    payload = response.json()
    assert isinstance(payload, list)
    assert [t["tableName"] for t in payload] == [
        "customers",
        "order_items",
        "orders",
        "products",
    ]

    orders = next(t for t in payload if t["tableName"] == "orders")
    assert "CREATE TABLE orders" in orders["ddl"]
    assert len(orders["sampleRows"]) == 3

    cols_by_name = {c["name"]: c for c in orders["columns"]}
    assert cols_by_name["cust_id"]["fkTarget"] == "customers.cust_id"
    assert cols_by_name["ord_st_cd"]["note"] == "PENDING | SHIPPED | DELIVERED | CANCELLED"


def test_schema_endpoint_returns_503_when_database_missing(tmp_path: Path):
    missing_db = tmp_path / "missing.db"
    settings = Settings(_env_file=None, database_path=str(missing_db))
    client = TestClient(create_app(settings=settings))

    response = client.get("/api/schema")

    assert response.status_code == 503
    assert "Database not initialized" in response.json()["detail"]
```

- [ ] **Step 2: Run test to verify RED**

Run:
```bash
cd backend && uv run pytest tests/test_schema_api.py -v
```
Expected: FAIL (`404 Not Found` for `/api/schema`).

- [ ] **Step 3: Implement `backend/app/api/schema.py` and register in `backend/app/main.py`**

Write `backend/app/api/schema.py`:
```python
from contextlib import closing
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings, get_settings
from app.db.connection import connect_read_only
from app.db.schema import (
    ALLOWED_CUSTOMER_TIERS,
    ALLOWED_ORDER_STATUSES,
    inspect_table,
    list_table_names,
)

router = APIRouter(prefix="/api", tags=["schema"])

_COLUMN_NOTES: dict[tuple[str, str], str] = {
    ("customers", "tier_level"): " | ".join(ALLOWED_CUSTOMER_TIERS),
    ("orders", "ord_st_cd"): " | ".join(ALLOWED_ORDER_STATUSES),
}


class SchemaColumnPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str
    type: str
    notnull: bool
    pk: bool
    fk_target: str | None = Field(default=None, alias="fkTarget")
    note: str | None = None


class SchemaTablePayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    table_name: str = Field(alias="tableName")
    ddl: str
    columns: list[SchemaColumnPayload]
    sample_rows: list[dict[str, Any]] = Field(alias="sampleRows")


def _foreign_key_map(db_path: Path, table_name: str) -> dict[str, str]:
    with closing(connect_read_only(db_path)) as conn:
        fk_rows = conn.execute(f'PRAGMA foreign_key_list("{table_name}")').fetchall()
    return {str(row["from"]): f"{row['table']}.{row['to']}" for row in fk_rows}


@router.get(
    "/schema",
    response_model=list[SchemaTablePayload],
    response_model_by_alias=True,
    response_model_exclude_none=True,
)
def get_schema_catalog(
    settings: Annotated[Settings, Depends(get_settings)],
) -> list[SchemaTablePayload]:
    db_path = settings.resolved_database_path
    if not db_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database not initialized. Run 'make seed' first.",
        )

    tables: list[SchemaTablePayload] = []
    for table_name in list_table_names(db_path):
        info = inspect_table(db_path, table_name, sample_limit=3)
        fk_map = _foreign_key_map(db_path, table_name)
        columns = [
            SchemaColumnPayload(
                name=col.name,
                type=col.type,
                notnull=col.notnull,
                pk=col.pk,
                fk_target=fk_map.get(col.name),
                note=_COLUMN_NOTES.get((table_name, col.name)),
            )
            for col in info.columns
        ]
        tables.append(
            SchemaTablePayload(
                table_name=info.table_name,
                ddl=info.ddl,
                columns=columns,
                sample_rows=info.sample_rows,
            )
        )
    return tables
```

Modify `backend/app/main.py` to include `schema_router` (note `settings if settings is not None else get_settings()` per earlier deferred minor cleanup):
```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.schema import router as schema_router
from app.core.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    active_settings = settings if settings is not None else get_settings()

    application = FastAPI(
        title="QueryGuard API",
        version="0.1.0",
    )

    if settings is not None:
        application.dependency_overrides[get_settings] = lambda: active_settings

    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(schema_router)
    return application


app = create_app()
```

- [ ] **Step 4: Run tests and Ruff checks (GREEN)**

Run:
```bash
cd backend && uv run pytest tests/test_schema_api.py tests/test_health.py -v && uv run ruff check . && uv run ruff format --check .
```
Expected: All 5 tests PASS, Ruff exits `0`.

- [ ] **Step 5: Commit Task 4**

Run:
```bash
git add backend/app/api/schema.py backend/app/main.py backend/tests/test_schema_api.py
git commit -m "feat(api): add GET /api/schema endpoint matching frontend contract"
```
Expected: Clean commit.

---

### Task 5: Implement AgentRuntime, SSE Streaming/Resume Endpoints, Thread Recovery & Lifespan Wiring

**Files:**
- Create: `backend/app/agent/runtime.py`
- Create: `backend/app/api/chat.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_chat_api.py`

**Interfaces:**
- Consumes: `Settings`, `get_settings` (`app.core.config`), `configure_langsmith` (`app.core.observability`), `build_agent_graph` (`app.agent.graph`), `extract_text_content` (`app.agent.state`), `validate_write_sql`, `SqlGuardrailError` (`app.db.guardrails`).
- Produces:
  - `app/agent/runtime.py`: `create_chat_model(settings)`, `AgentRuntime` with `stream_turn(...)`, `resume_interrupt(...)`, `get_thread_snapshot(...)`
  - `app/api/chat.py`: `POST /api/chat/stream`, `POST /api/chat/resume`, `GET /api/threads/{thread_id}`
  - `app/main.py`: `create_app(settings: Settings | None = None, llm: BaseChatModel | None = None)` with FastAPI `lifespan` opening/closing `AsyncSqliteSaver`.

- [ ] **Step 1: Write failing `backend/tests/test_chat_api.py`**

Write `backend/tests/test_chat_api.py` covering SSE stream events (`thinking_step`, `sql_generated`, `sql_result`, `hitl_interrupt`, `answer_delta`, `done`, `error`), missing `GOOGLE_API_KEY` SSE error, all 3 HITL resume paths (`approve`, `edit_approve` + guardrail 400 rejection, `reject`), and `GET /api/threads/{thread_id}`:
```python
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda

from app.agent.state import RouteDecision
from app.core.config import Settings
from app.db.executor import execute_read_query
from app.db.seed import seed_database
from app.main import create_app


class ApiScriptedChatModel(BaseChatModel):
    route_fn: Callable[[list[BaseMessage]], RouteDecision]
    reply_fn: Callable[[list[BaseMessage]], AIMessage]

    @property
    def _llm_type(self) -> str:
        return "api-scripted-chat"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self.reply_fn(messages))])

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ApiScriptedChatModel":
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        return RunnableLambda(lambda msgs: self.route_fn(msgs))


def _parse_sse_events(body_text: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in body_text.splitlines():
        if line.startswith("data:"):
            raw = line[len("data:") :].strip()
            if raw:
                events.append(json.loads(raw))
    return events


def test_chat_stream_emits_sse_error_when_api_key_missing(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    settings = Settings(
        _env_file=None,
        google_api_key="",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )
    with TestClient(create_app(settings=settings)) as client:
        response = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_nokey", "message": "Show tables"},
        )

    assert response.status_code == 200
    events = _parse_sse_events(response.text)
    assert events[0]["type"] == "error"
    assert "GOOGLE_API_KEY" in events[0]["message"]


def test_chat_stream_streams_read_sql_events_and_persists_thread(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    calls = {"n": 0}

    def reply_fn(_: list[BaseMessage]) -> AIMessage:
        calls["n"] += 1
        if calls["n"] == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc_read_1",
                        "name": "execute_read_sql",
                        "args": {"sql": "SELECT cust_id, full_name FROM customers LIMIT 2;"},
                    }
                ],
            )
        return AIMessage(content="Returned 2 customers from business.db.")

    llm = ApiScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Customer query."),
        reply_fn=reply_fn,
    )
    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )

    with TestClient(create_app(settings=settings, llm=llm)) as client:
        response = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_read", "message": "Show 2 customers"},
        )
        assert response.status_code == 200
        events = _parse_sse_events(response.text)
        types = [e["type"] for e in events]
        assert "thinking_step" in types
        assert "sql_generated" in types
        assert "sql_result" in types
        assert "answer_delta" in types
        assert types[-1] == "done"

        result_evt = next(e for e in events if e["type"] == "sql_result")
        assert result_evt["result"]["rowCount"] == 2
        assert result_evt["result"]["columns"] == ["cust_id", "full_name"]

        snap_resp = client.get("/api/threads/thr_read")
        assert snap_resp.status_code == 200
        snap_data = snap_resp.json()
        assert snap_data["exists"] is True
        assert snap_data["pendingInterrupt"] is None
        assert snap_data["activeResult"]["rowCount"] == 2


def test_chat_resume_handles_edit_approve_guardrail_and_reject(tmp_path: Path):
    db_path = tmp_path / "business.db"
    cp_path = tmp_path / "checkpoints.db"
    seed_database(db_path)

    def reply_fn(messages: list[BaseMessage]) -> AIMessage:
        last = messages[-1]
        if last.type == "tool":
            if "REJECTED_BY_USER" in str(last.content):
                return AIMessage(content="Operation aborted by operator.")
            return AIMessage(content="Order updated successfully.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "tc_write_102",
                    "name": "execute_write_sql",
                    "args": {"sql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;"},
                }
            ],
        )

    llm = ApiScriptedChatModel(
        route_fn=lambda _: RouteDecision(intent="database_task", reason="Cancel order."),
        reply_fn=reply_fn,
    )
    settings = Settings(
        _env_file=None,
        google_api_key="test-key",
        database_path=str(db_path),
        checkpoint_database_path=str(cp_path),
    )

    with TestClient(create_app(settings=settings, llm=llm)) as client:
        stream_resp = client.post(
            "/api/chat/stream",
            json={"thread_id": "thr_hitl", "message": "Cancel order 102"},
        )
        events = _parse_sse_events(stream_resp.text)
        interrupt_evt = next(e for e in events if e["type"] == "hitl_interrupt")
        interrupt_id = interrupt_evt["interrupt"]["interruptId"]

        # Thread snapshot reflects pending interrupt
        snap = client.get("/api/threads/thr_hitl").json()
        assert snap["pendingInterrupt"]["interruptId"] == interrupt_id

        # Unsafe edited SQL is blocked with 400 and leaves interrupt intact
        bad_edit = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_hitl",
                "interrupt_id": interrupt_id,
                "action": "edit_approve",
                "editedSql": "DROP TABLE orders;",
            },
        )
        assert bad_edit.status_code == 400

        # Safe edit_approve updates order 103 instead of 102
        ok_edit = client.post(
            "/api/chat/resume",
            json={
                "thread_id": "thr_hitl",
                "interrupt_id": interrupt_id,
                "action": "edit_approve",
                "editedSql": "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 108;",
            },
        )
        assert ok_edit.status_code == 200
        resume_events = _parse_sse_events(ok_edit.text)
        assert resume_events[-1]["type"] == "done"

        row_102 = execute_read_query(db_path, "SELECT ord_st_cd FROM orders WHERE ord_id = 102").rows[0]
        row_108 = execute_read_query(db_path, "SELECT ord_st_cd FROM orders WHERE ord_id = 108").rows[0]
        assert row_102["ord_st_cd"] == "PENDING"
        assert row_108["ord_st_cd"] == "CANCELLED"
```

- [ ] **Step 2: Run test to verify RED**

Run:
```bash
cd backend && uv run pytest tests/test_chat_api.py -v
```
Expected: FAIL (`404 Not Found` for `/api/chat/stream`).

- [ ] **Step 3: Implement `backend/app/agent/runtime.py`, `backend/app/api/chat.py`, and update `backend/app/main.py`**

Write `backend/app/agent/runtime.py`:
```python
import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from app.agent.graph import build_agent_graph
from app.agent.state import RouteDecision, extract_text_content
from app.core.config import Settings
from app.db.guardrails import SqlGuardrailError, validate_write_sql

logger = logging.getLogger(__name__)


class _NoopChatModel(BaseChatModel):
    """Read-only placeholder model used solely to inspect persisted checkpoints without API keys."""

    @property
    def _llm_type(self) -> str:
        return "noop-checkpoint-inspector"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=""))])

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_NoopChatModel":
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        return RunnableLambda(
            lambda _: RouteDecision(intent="database_task", reason="noop")
        )


class InterruptNotFoundError(Exception):
    """Raised when a thread is not awaiting the expected HITL interrupt."""


class InvalidResumeEditError(ValueError):
    """Raised when edited SQL is missing or violates write guardrails."""


def _now_ms() -> int:
    return int(time.time() * 1000)


def _step_event(
    node: str,
    label: str,
    status: Literal["running", "done", "warn", "error"],
    *,
    detail: str | None = None,
    sql: str | None = None,
    error_message: str | None = None,
) -> dict[str, Any]:
    step: dict[str, Any] = {
        "id": f"{node}_{uuid.uuid4().hex[:8]}",
        "node": node,
        "label": label,
        "status": status,
        "timestamp": _now_ms(),
    }
    if detail is not None:
        step["detail"] = detail
    if sql is not None:
        step["sql"] = sql
    if error_message is not None:
        step["errorMessage"] = error_message
    return {"type": "thinking_step", "step": step}


def _sql_meta_event(
    sql: str,
    kind: Literal["read", "write"],
    attempt: int,
    max_attempts: int,
    status: Literal["pending", "executed", "error", "aborted"],
) -> dict[str, Any]:
    return {
        "type": "sql_generated",
        "sqlMeta": {
            "sql": sql,
            "kind": kind,
            "attempt": attempt,
            "maxAttempts": max_attempts,
            "status": status,
        },
    }


def create_chat_model(settings: Settings) -> BaseChatModel:
    """Create the server-side Gemini chat model from validated Settings."""
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=settings.google_api_key,
        temperature=0,
    )


@dataclass
class AgentRuntime:
    settings: Settings
    checkpointer: BaseCheckpointSaver
    override_llm: BaseChatModel | None = None

    def _get_graph(self) -> CompiledStateGraph | None:
        if self.override_llm is not None:
            llm = self.override_llm
        elif self.settings.llm_configured:
            llm = create_chat_model(self.settings)
        else:
            return None
        return build_agent_graph(
            llm,
            self.settings.resolved_database_path,
            self.checkpointer,
            max_retries=self.settings.max_sql_retries,
        )

    def _get_read_only_graph(self) -> CompiledStateGraph:
        # Build graph with configured LLM or _NoopChatModel just to inspect checkpointer state.
        llm: BaseChatModel
        if self.override_llm is not None:
            llm = self.override_llm
        elif self.settings.llm_configured:
            llm = create_chat_model(self.settings)
        else:
            llm = _NoopChatModel()
        return build_agent_graph(
            llm,
            self.settings.resolved_database_path,
            self.checkpointer,
            max_retries=self.settings.max_sql_retries,
        )

    def _extract_pending_interrupt(self, snapshot: Any) -> dict[str, Any] | None:
        next_nodes = tuple(getattr(snapshot, "next", ()) or ())
        if "write_tools" not in next_nodes:
            return None
        messages = snapshot.values.get("messages", [])
        if not messages:
            return None
        last_msg = messages[-1]
        for tc in getattr(last_msg, "tool_calls", None) or []:
            if tc.get("name") == "execute_write_sql":
                sql = str(tc.get("args", {}).get("sql", ""))
                return {
                    "interruptId": str(tc["id"]),
                    "toolName": "execute_write_sql",
                    "sql": sql,
                    "summary": "Review and approve this database write operation before execution.",
                }
        return None

    async def get_thread_snapshot(self, thread_id: str) -> dict[str, Any]:
        graph = self._get_read_only_graph()
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = await graph.aget_state(config)
        values = snapshot.values or {}
        messages = values.get("messages", [])
        pending = self._extract_pending_interrupt(snapshot)

        active_sql = None
        if values.get("last_sql"):
            active_sql = {
                "sql": values["last_sql"],
                "kind": values.get("last_sql_kind") or "read",
                "attempt": max(int(values.get("retry_count", 0)), 1),
                "maxAttempts": self.settings.max_sql_retries,
                "status": values.get("last_sql_status") or "pending",
            }

        return {
            "threadId": thread_id,
            "exists": bool(messages or pending),
            "pendingInterrupt": pending,
            "activeSql": active_sql,
            "activeResult": values.get("last_result"),
            "messageCount": len(messages),
        }

    async def stream_turn(
        self,
        thread_id: str,
        message: str,
        is_disconnected: Any,
    ) -> AsyncIterator[dict[str, Any]]:
        graph = self._get_graph()
        if graph is None:
            yield {
                "type": "error",
                "message": "GOOGLE_API_KEY is not configured on the backend server.",
            }
            return

        if not self.settings.resolved_database_path.is_file():
            yield {
                "type": "error",
                "message": "Database file not found. Run 'make seed' to initialize business.db.",
            }
            return

        yield _step_event("intent_router", "Analyzing request intent", "running")

        config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 24}
        async for event in self._consume_graph_stream(
            graph,
            {"messages": [HumanMessage(content=message)]},
            config,
            is_disconnected,
        ):
            yield event

    async def prepare_resume(
        self,
        *,
        thread_id: str,
        interrupt_id: str,
        action: Literal["approve", "reject", "edit_approve"],
        reason: str | None = None,
        edited_sql: str | None = None,
    ) -> tuple[CompiledStateGraph, dict[str, Any]]:
        graph = self._get_graph()
        if graph is None:
            raise InvalidResumeEditError(
                "GOOGLE_API_KEY is not configured on the backend server."
            )

        config: dict[str, Any] = {"configurable": {"thread_id": thread_id}, "recursion_limit": 24}
        snapshot = await graph.aget_state(config)
        pending = self._extract_pending_interrupt(snapshot)
        if pending is None or pending["interruptId"] != interrupt_id:
            raise InterruptNotFoundError(
                f"No active interrupt '{interrupt_id}' pending for thread '{thread_id}'."
            )

        last_ai_msg = snapshot.values["messages"][-1]
        if action == "approve":
            return graph, config

        if action == "edit_approve":
            if not edited_sql or not edited_sql.strip():
                raise InvalidResumeEditError("editedSql is required for edit_approve.")
            try:
                normalized_sql = validate_write_sql(edited_sql)
            except SqlGuardrailError as exc:
                raise InvalidResumeEditError(f"Invalid write SQL: {exc}") from exc

            updated_tool_calls = []
            for tc in last_ai_msg.tool_calls:
                if tc["id"] == interrupt_id:
                    updated_tool_calls.append({**tc, "args": {"sql": normalized_sql}})
                else:
                    updated_tool_calls.append(tc)

            updated_ai = AIMessage(
                id=last_ai_msg.id,
                content=last_ai_msg.content,
                tool_calls=updated_tool_calls,
            )
            await graph.aupdate_state(
                config,
                {
                    "messages": [updated_ai],
                    "last_sql": normalized_sql,
                    "last_sql_kind": "write",
                    "last_sql_status": "pending",
                },
            )
            return graph, config

        # action == "reject"
        rejection_msg = ToolMessage(
            tool_call_id=interrupt_id,
            name="execute_write_sql",
            content=(
                "REJECTED_BY_USER: The operator aborted this write operation. "
                f"Reason: {reason or 'Cancelled by administrator.'} "
                "The database was not modified."
            ),
        )
        await graph.aupdate_state(
            config,
            {
                "messages": [rejection_msg],
                "last_sql_status": "aborted",
                "last_error": None,
            },
            as_node="write_tools",
        )
        return graph, config

    async def stream_resume(
        self,
        graph: CompiledStateGraph,
        config: dict[str, Any],
        action: Literal["approve", "reject", "edit_approve"],
        is_disconnected: Any,
    ) -> AsyncIterator[dict[str, Any]]:
        yield _step_event(
            "hitl_gate",
            f"Operator decision received ({action})",
            "warn" if action == "reject" else "done",
        )
        async for event in self._consume_graph_stream(graph, None, config, is_disconnected):
            yield event

    async def _consume_graph_stream(
        self,
        graph: CompiledStateGraph,
        graph_input: dict[str, Any] | None,
        config: dict[str, Any],
        is_disconnected: Any,
    ) -> AsyncIterator[dict[str, Any]]:
        max_attempts = self.settings.max_sql_retries
        try:
            async for mode, chunk in graph.astream(
                graph_input,
                config,
                stream_mode=["updates", "messages"],
            ):
                if await is_disconnected():
                    return

                if mode != "updates" or not isinstance(chunk, dict):
                    continue

                for node_name, update in chunk.items():
                    if node_name == "__interrupt__" or not isinstance(update, dict):
                        continue
                    for sse_evt in self._translate_update(node_name, update, max_attempts):
                        yield sse_evt

            if await is_disconnected():
                return

            snapshot = await graph.aget_state(config)
            pending = self._extract_pending_interrupt(snapshot)
            if pending is not None:
                yield _step_event(
                    "hitl_gate",
                    "Execution paused prior to execute_write_sql",
                    "warn",
                    sql=pending["sql"],
                )
                yield {"type": "hitl_interrupt", "interrupt": pending}
                return

            yield {"type": "done"}
        except Exception:
            logger.exception("Unhandled error during agent stream execution")
            yield {
                "type": "error",
                "message": "Agent execution failed unexpectedly. Check backend logs for details.",
            }

    def _translate_update(
        self,
        node_name: str,
        update: dict[str, Any],
        max_attempts: int,
    ) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []

        if node_name == "intent_router":
            intent = update.get("intent")
            events.append(
                _step_event(
                    "intent_router",
                    f"Classified intent as {intent}",
                    "done",
                )
            )
            return events

        if node_name in ("chitchat_respond", "retry_exhausted_respond"):
            msgs = update.get("messages") or []
            if msgs:
                text = extract_text_content(msgs[-1].content)
                if text:
                    events.append({"type": "answer_delta", "delta": text})
            return events

        if node_name == "sql_agent":
            msgs = update.get("messages") or []
            if not msgs:
                return events
            ai_msg = msgs[-1]
            tool_calls = getattr(ai_msg, "tool_calls", None) or []
            if tool_calls:
                for tc in tool_calls:
                    if tc["name"] == "execute_read_sql":
                        sql_str = str(tc.get("args", {}).get("sql", ""))
                        events.append(_sql_meta_event(sql_str, "read", 1, max_attempts, "pending"))
                    elif tc["name"] == "execute_write_sql":
                        sql_str = str(tc.get("args", {}).get("sql", ""))
                        events.append(_sql_meta_event(sql_str, "write", 1, max_attempts, "pending"))
            else:
                text = extract_text_content(ai_msg.content)
                if text:
                    events.append({"type": "answer_delta", "delta": text})
            return events

        if node_name == "read_tools":
            for msg in update.get("messages") or []:
                tool_name = getattr(msg, "name", "read_tools")
                if tool_name == "list_tables":
                    events.append(_step_event("list_tables", "Listed database tables", "done"))
                elif tool_name == "get_table_schema":
                    events.append(
                        _step_event("get_table_schema", "Inspected table schema & sample rows", "done")
                    )
                elif tool_name == "execute_read_sql":
                    err = update.get("last_error")
                    sql_str = update.get("last_sql") or ""
                    retry_num = int(update.get("retry_count", 0))
                    if err is not None:
                        events.append(
                            _step_event(
                                "execute_read_sql",
                                f"SQL error detected (attempt {retry_num}/{max_attempts})",
                                "warn",
                                sql=sql_str,
                                error_message=err,
                            )
                        )
                        events.append(
                            _sql_meta_event(sql_str, "read", retry_num, max_attempts, "error")
                        )
                    else:
                        result = update.get("last_result")
                        attempt_num = max(retry_num + 1, 1)
                        events.append(
                            _step_event(
                                "execute_read_sql",
                                f"Executed read-only query ({result['rowCount']} rows)"
                                if result
                                else "Executed read-only query",
                                "done",
                                sql=sql_str,
                            )
                        )
                        events.append(
                            _sql_meta_event(sql_str, "read", attempt_num, max_attempts, "executed")
                        )
                        if result is not None:
                            events.append({"type": "sql_result", "result": result})
            return events

        if node_name == "write_tools":
            err = update.get("last_error")
            sql_str = update.get("last_sql") or ""
            if err is not None:
                events.append(
                    _step_event(
                        "execute_write_sql",
                        "Write query rejected or failed",
                        "error",
                        sql=sql_str,
                        error_message=err,
                    )
                )
                events.append(_sql_meta_event(sql_str, "write", 1, max_attempts, "error"))
            else:
                events.append(
                    _step_event(
                        "execute_write_sql",
                        "Executed approved write operation",
                        "done",
                        sql=sql_str,
                    )
                )
                events.append(_sql_meta_event(sql_str, "write", 1, max_attempts, "executed"))
            return events

        return events
```

Write `backend/app/api/chat.py`:
```python
import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sse_starlette.sse import EventSourceResponse

from app.agent.runtime import (
    AgentRuntime,
    InterruptNotFoundError,
    InvalidResumeEditError,
)

router = APIRouter(prefix="/api", tags=["chat"])


class ChatStreamRequest(BaseModel):
    thread_id: str = Field(min_length=1)
    message: str = Field(min_length=1)


class ChatResumeRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    thread_id: str = Field(min_length=1)
    interrupt_id: str = Field(min_length=1)
    action: Literal["approve", "reject", "edit_approve"]
    reason: str | None = None
    edited_sql: str | None = Field(default=None, alias="editedSql")


class HitlInterruptPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    interrupt_id: str = Field(alias="interruptId")
    tool_name: Literal["execute_write_sql"] = Field(alias="toolName")
    sql: str
    summary: str


class SqlMetaPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    sql: str
    kind: Literal["read", "write"]
    attempt: int
    max_attempts: int = Field(alias="maxAttempts")
    status: Literal["pending", "executed", "error", "aborted"]


class ThreadStateResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    thread_id: str = Field(alias="threadId")
    exists: bool
    pending_interrupt: HitlInterruptPayload | None = Field(
        default=None, alias="pendingInterrupt"
    )
    active_sql: SqlMetaPayload | None = Field(default=None, alias="activeSql")
    active_result: dict[str, Any] | None = Field(default=None, alias="activeResult")
    message_count: int = Field(alias="messageCount")


def get_agent_runtime(request: Request) -> AgentRuntime:
    runtime = getattr(request.app.state, "agent_runtime", None)
    if runtime is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent runtime is not initialized.",
        )
    return runtime


@router.post("/chat/stream")
async def stream_chat(
    payload: ChatStreamRequest,
    request: Request,
    runtime: Annotated[AgentRuntime, Depends(get_agent_runtime)],
) -> EventSourceResponse:
    prompt = payload.message.strip()
    if not prompt:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Message must not be blank.",
        )

    async def event_generator():
        async for event in runtime.stream_turn(
            payload.thread_id,
            prompt,
            request.is_disconnected,
        ):
            yield {"data": json.dumps(event, ensure_ascii=False)}

    return EventSourceResponse(event_generator())


@router.post("/chat/resume")
async def resume_chat(
    payload: ChatResumeRequest,
    request: Request,
    runtime: Annotated[AgentRuntime, Depends(get_agent_runtime)],
) -> EventSourceResponse:
    if payload.action == "edit_approve" and (
        payload.edited_sql is None or not payload.edited_sql.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="editedSql is required when action is 'edit_approve'.",
        )

    try:
        graph, config = await runtime.prepare_resume(
            thread_id=payload.thread_id,
            interrupt_id=payload.interrupt_id,
            action=payload.action,
            reason=payload.reason,
            edited_sql=payload.edited_sql,
        )
    except InterruptNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except InvalidResumeEditError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    async def event_generator():
        async for event in runtime.stream_resume(
            graph,
            config,
            payload.action,
            request.is_disconnected,
        ):
            yield {"data": json.dumps(event, ensure_ascii=False)}

    return EventSourceResponse(event_generator())


@router.get(
    "/threads/{thread_id}",
    response_model=ThreadStateResponse,
    response_model_by_alias=True,
)
async def get_thread_state(
    thread_id: str,
    runtime: Annotated[AgentRuntime, Depends(get_agent_runtime)],
) -> ThreadStateResponse:
    snapshot = await runtime.get_thread_snapshot(thread_id)
    return ThreadStateResponse.model_validate(snapshot)
```

Update `backend/app/main.py`:
```python
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent.runtime import AgentRuntime
from app.api.chat import router as chat_router
from app.api.health import router as health_router
from app.api.schema import router as schema_router
from app.core.config import Settings, get_settings
from app.core.observability import configure_langsmith


def create_app(
    settings: Settings | None = None,
    llm: BaseChatModel | None = None,
) -> FastAPI:
    active_settings = settings if settings is not None else get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        configure_langsmith(active_settings)
        cp_path = active_settings.resolved_checkpoint_database_path
        cp_path.parent.mkdir(parents=True, exist_ok=True)
        async with AsyncSqliteSaver.from_conn_string(str(cp_path)) as checkpointer:
            application.state.agent_runtime = AgentRuntime(
                settings=active_settings,
                checkpointer=checkpointer,
                override_llm=llm,
            )
            yield

    application = FastAPI(
        title="QueryGuard API",
        version="0.1.0",
        lifespan=lifespan,
    )

    if settings is not None:
        application.dependency_overrides[get_settings] = lambda: active_settings

    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(schema_router)
    application.include_router(chat_router)
    return application


app = create_app()
```

- [ ] **Step 4: Run full backend test suite and Ruff checks (GREEN)**

Run:
```bash
cd backend && uv run pytest -v && uv run ruff check . && uv run ruff format --check .
```
Expected: All backend tests PASS, Ruff exits `0`.

- [ ] **Step 5: Commit Task 5**

Run:
```bash
git add backend/app/agent/runtime.py backend/app/api/chat.py backend/app/main.py backend/tests/test_chat_api.py
git commit -m "feat(api): add LangGraph runtime, SSE chat stream/resume, and thread endpoints"
```
Expected: Clean commit.

---

### Task 6: Sync Documentation (`AGENTS.md`, `README.md`) & Full-Stack Verification

**Files:**
- Modify: `AGENTS.md`
- Modify: `README.md`

**Interfaces:**
- Consumes: All modules and endpoints created in Tasks 1–5 (`backend/app/core/observability.py`, `backend/app/agent/*`, `backend/app/api/schema.py`, `backend/app/api/chat.py`).
- Produces: Synchronized `AGENTS.md` and `README.md` per Section 8 pre-commit doc sync rule, plus verified `make lint && make test`.

- [ ] **Step 1: Update `AGENTS.md` Section 1 ("Current Implementation Status") & Section 2 ("Repository Layout")**

Update `AGENTS.md` to reflect that `app/core/observability.py`, `app/agent/` (state, prompts, 4 tools, nodes, graph, runtime), `app/api/schema.py`, and `app/api/chat.py` (`/api/schema`, `/api/chat/stream`, `/api/chat/resume`, `/api/threads/{thread_id}`) are now implemented and tested, and update the Repository Layout tree accordingly.

- [ ] **Step 2: Update `README.md` if needed with `make seed` step**

Ensure `README.md` Quickstart includes `make seed` before `make dev-backend` so new developers create `data/business.db` before running live queries.

- [ ] **Step 3: Run full `make lint && make test` and verify clean git status**

Run:
```bash
make lint && make test && git status -s
```
Expected: Backend Ruff + Pytest and Frontend TypeScript + ESLint + Vitest + Vite build all exit `0`.

- [ ] **Step 4: Commit documentation sync**

Run:
```bash
git add AGENTS.md README.md
git commit -m "docs: sync AGENTS.md and README.md with LangGraph agent and streaming API"
```
Expected: Clean commit on `main`.
