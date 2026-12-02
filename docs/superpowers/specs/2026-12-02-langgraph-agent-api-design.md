# QueryGuard LangGraph Agent & Streaming API Design Spec

**Date:** 2026-12-02
**Project:** QueryGuard (`langgraph-sql-operator`)
**Status:** Draft for Review
**Scope:** Backend LangGraph SQL Operator Agent (`backend/app/agent/`), LangSmith wiring (`backend/app/core/`), and Live FastAPI HTTP/SSE Endpoints (`backend/app/api/`)

---

## 1. Purpose & Scope

### In-Scope
Implement the autonomous Text-to-SQL & Database Action Agent and wire it to the already-implemented SQLite database layer (`backend/app/db/`) and Emerald Studio React UI (`frontend/src/lib/`):
1. **Configuration & Observability (`backend/app/core/`):**
   - Extend `Settings` in `app/core/config.py` with `checkpoint_database_path` (`data/checkpoints.db`) and `max_sql_retries` (`3`).
   - Propagate enabled `LANGSMITH_*` settings safely to `os.environ` (`app/core/observability.py`) per PRD NFR-03.
2. **4 Decoupled Agent Tools (`backend/app/agent/tools.py`):**
   - `list_tables`, `get_table_schema`, `execute_read_sql`, `execute_write_sql` built over `app/db/schema.py` and `app/db/executor.py`.
3. **LangGraph State Machine (`backend/app/agent/`):**
   - Structured-output intent router (`chitchat_or_out_of_scope` vs `database_task`).
   - ReAct SQL agent loop with self-correction (`max_retries = 3`).
   - Separate `read_tools` and `write_tools` nodes with static breakpoint `interrupt_before=["write_tools"]`.
   - Separate SQLite checkpointer (`data/checkpoints.db`) via `AsyncSqliteSaver`.
4. **Live API & SSE Endpoints (`backend/app/api/`):**
   - `GET /api/schema` returning `SchemaTable[]` matching `frontend/src/lib/types.ts`.
   - `POST /api/chat/stream` streaming `AgentStreamEvent` payloads over SSE (`sse-starlette`).
   - `POST /api/chat/resume` handling HITL `approve`, `reject`, and `edit_approve` decisions.
   - `GET /api/threads/{thread_id}` returning server-side checkpoint state & pending interrupt recovery.

### Explicitly Out-of-Scope
- Modifying `frontend/` UI components (already complete in commit `71e3faa`).
- Enterprise auth (OAuth2, SSO, JWT), multi-database federation, or vector RAG (per `PRD.md` Section 1.3).
- Modifying `backend/app/db/` schema/seed/guardrails (already complete in commits `62a58c5`, `bc0b71e`).

---

## 2. Global Constraints & Invariants

- **Python & Package Manager:** Python `3.12` (`>=3.12,<3.13`), managed via `uv`. No new third-party dependencies needed (all required packages `langgraph`, `langchain-google-genai`, `langgraph-checkpoint-sqlite`, `aiosqlite`, `langsmith`, `sse-starlette` are already installed).
- **Zero-Secret Boot (AGENTS.md Section 3):** FastAPI app startup, `/api/health`, `/api/schema`, `/api/threads/{thread_id}`, and all automated tests MUST pass when `GOOGLE_API_KEY` and `LANGSMITH_API_KEY` are empty.
- **Defense-in-Depth Security (PRD NFR-02):**
  - `GOOGLE_API_KEY` and `LANGSMITH_API_KEY` never appear in logs, HTTP responses, or SSE events.
  - `execute_read_sql` calls `execute_read_query()` (which validates read-only SQL via `validate_read_sql` AND opens SQLite with `file:<path>?mode=ro`).
  - `execute_write_sql` and `edit_approve` validate DML via `validate_write_sql` (rejecting DDL, `PRAGMA`, `ATTACH`, multi-statement `;`) and run only after HITL approval.
- **Database Isolation:** `data/business.db` (domain tables) and `data/checkpoints.db` (LangGraph `AsyncSqliteSaver` tables) MUST remain separate SQLite files.
- **Ruff & FastAPI Rules:** Line length `<= 100`, Ruff `E, F, I, UP, B`, `Annotated[..., Depends(...)]` for all dependencies, explicit `if settings is not None:` checks, no silent `except Exception: pass`.

---

## 3. Architecture & Module Layout

```text
backend/app/
├── core/
│   ├── config.py             # Add checkpoint_database_path, max_sql_retries, resolved_checkpoint_database_path
│   └── observability.py      # configure_langsmith(settings) -> bool (safe os.environ propagation)
├── agent/
│   ├── __init__.py
│   ├── state.py              # AgentState(TypedDict), RouteDecision(BaseModel), DEFAULT_MAX_RETRIES=3
│   ├── prompts.py            # INTENT_ROUTER_SYSTEM_PROMPT, CHITCHAT_SYSTEM_PROMPT, SQL_AGENT_SYSTEM_PROMPT
│   ├── tools.py              # create_db_tools(db_path, ...) -> DbToolBundle (list_tables, get_table_schema, execute_read_sql, execute_write_sql)
│   ├── nodes.py              # Node & router callables for StateGraph
│   ├── graph.py              # build_agent_graph(llm, db_path, checkpointer, max_retries=3)
│   └── runtime.py            # AgentRuntime lifecycle + create_chat_model(settings) + SSE stream translators
└── api/
    ├── health.py             # Existing GET /api/health
    ├── schema.py             # GET /api/schema -> list[SchemaTablePayload]
    └── chat.py               # POST /api/chat/stream, POST /api/chat/resume, GET /api/threads/{thread_id}
```

Dependency direction remains strictly `api -> agent/db -> core` (and `agent -> db -> core`).

---

## 4. Detailed Backend Design

### 4.1. Configuration & Observability (`app/core/`)
- **`app/core/config.py`:**
  - Add `checkpoint_database_path: str = "data/checkpoints.db"` and `max_sql_retries: int = 3` (with `ge=1, le=10`).
  - Add `@property def resolved_checkpoint_database_path(self) -> Path` resolving against `ROOT_DIR` identically to `resolved_database_path`.
  - Update `.env.example` with `CHECKPOINT_DATABASE_PATH=data/checkpoints.db`.
- **`app/core/observability.py`:**
  - `configure_langsmith(settings: Settings) -> bool`:
    - When `settings.langsmith_enabled` is `True`, sets `os.environ["LANGSMITH_TRACING"] = "true"`, `os.environ["LANGCHAIN_TRACING_V2"] = "true"`, `os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key.strip()`, and `os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project.strip() or "queryguard-dev"`.
    - When `settings.langsmith_enabled` is `False`, sets `os.environ["LANGSMITH_TRACING"] = "false"` and `os.environ["LANGCHAIN_TRACING_V2"] = "false"` (without deleting developer keys unless unset) and returns `False`.
    - Never logs API key values.

### 4.2. Agent State & Prompts (`app/agent/state.py`, `app/agent/prompts.py`)
- **`RouteDecision(BaseModel)`:**
  - `intent: Literal["chitchat_or_out_of_scope", "database_task"]`
  - `reason: str` (1-sentence rationale for observability)
- **`AgentState(TypedDict)`:**
  - `messages: Annotated[list[AnyMessage], add_messages]`
  - `intent: Literal["chitchat_or_out_of_scope", "database_task"] | None`
  - `retry_count: int`
  - `last_sql: str | None`
  - `last_sql_kind: Literal["read", "write"] | None`
  - `last_sql_status: Literal["pending", "executed", "error", "aborted"] | None`
  - `last_result: dict[str, Any] | None` *(JSON-serializable dict matching `QueryResultData`: `{columns, rows, rowCount, executionMs}`)*
  - `last_error: str | None`
- **Prompt Rules (`prompts.py`):**
  - Router prompt instructs classifier to inspect recent conversation turns so contextual follow-ups (e.g., *"What about Hanoi?"*) classify as `database_task`.
  - SQL Agent prompt enforces:
    1. Always inspect unknown schemas via `list_tables` and `get_table_schema` before guessing column names.
    2. Use `execute_read_sql` for `SELECT` queries; never combine read & write calls in one message.
    3. On `SQL_ERROR`, inspect schema / column names and rewrite cleanly.
    4. Before issuing `execute_write_sql`, verify target IDs/rows with `execute_read_sql` when helpful and propose one clean DML statement (`INSERT`/`UPDATE`/`DELETE`).

### 4.3. Four Decoupled Database Tools (`app/agent/tools.py`)
Create `build_db_tools(db_path: Path, *, max_ui_rows: int = 100, max_llm_rows: int = 50) -> DbTools`:
1. **`list_tables()`:**
   - Calls `list_table_names(db_path)` in `asyncio.to_thread` (or sync tool wrapped safely by `ToolNode`/node helper).
   - Returns JSON payload `{"tables": [...]}` (or formatted table list).
2. **`get_table_schema(table_names: list[str])`:**
   - Calls `inspect_table(db_path, name, sample_limit=3)` for each requested table.
   - If a table is unknown, catches `ValueError` and returns structured error text listing available tables so the agent recovers smoothly.
   - Returns DDL, column definitions, and 3 sample rows.
3. **`execute_read_sql(sql: str)`:**
   - Calls `execute_read_query(db_path, sql, max_rows=max_ui_rows)`.
   - **On success:** Stores full UI result (`columns`, `rows`, `rowCount`, `executionMs`) for `last_result`, and returns a compact JSON string to the LLM capped at `max_llm_rows` rows (with `truncated_for_llm: true` note if > `max_llm_rows`) so large tables never overflow LLM context.
   - **On error (`SqlGuardrailError`, `sqlite3.Error`, `FileNotFoundError`, `ValueError`):** Never raises unhandled exceptions; returns formatted error observation (`SQL_ERROR: <message>. Inspect schema with get_table_schema before retrying.`) and signals error status so `read_tools` increments `retry_count`.
4. **`execute_write_sql(sql: str)`:**
   - Calls `execute_write_query(db_path, sql)`.
   - Returns JSON `{"sql": ..., "rows_affected": ..., "execution_ms": ...}`.
   - On `SqlGuardrailError` or `sqlite3.Error`, returns structured `SQL_WRITE_ERROR: ...` observation so `sql_agent` explains failure safely.

### 4.4. LangGraph StateGraph Topology (`app/agent/nodes.py`, `app/agent/graph.py`)

```text
START
  └─> intent_router (uses llm.with_structured_output(RouteDecision) on recent turns; resets turn-level retry_count=0, last_error=None)
        ├─[chitchat_or_out_of_scope]─> chitchat_respond ─> END
        └─[database_task]────────────> sql_agent (llm.bind_tools([list_tables, get_table_schema, execute_read_sql, execute_write_sql]))
                                         ├─[no tool_calls]──────────────────> END
                                         ├─[calls write tool]───────────────> [INTERRUPT BEFORE] write_tools ─> sql_agent
                                         └─[calls read/schema tools]────────> read_tools
                                                                                ├─[retry_count >= max_retries and last_error is not None]─> retry_exhausted_respond ─> END
                                                                                └─[otherwise]─────────────────────────────────────────────> sql_agent
```

Key design details:
- **Deterministic `read_tools` & `write_tools` execution:**
  - Separating `read_tools` and `write_tools` guarantees `interrupt_before=["write_tools"]` freezes **only** prior to `execute_write_sql` (FR-09), while `list_tables`, `get_table_schema`, and `execute_read_sql` execute automatically.
  - **Parallel read+write safety guard:** If the LLM ever emits both a read tool call and `execute_write_sql` in the same `AIMessage`, route `sql_agent`'s output first or reject mixed read+write tool call cleanly via `ToolMessage` error, or strip/defer so `execute_write_sql` never bypasses `interrupt_before=["write_tools"]` and read calls are never skipped silently. Simplest deterministic rule: if `any(tc["name"] == "execute_write_sql" for tc in tool_calls)` AND `len(tool_calls) > 1`, route to a tool-validation node or return `ToolMessage` errors for extra calls while preserving `execute_write_sql` — even simpler and cleaner: route to `write_tools` only when `tool_calls` are exclusively `execute_write_sql` (and if mixed with read calls, run `read_tools` for non-write calls OR instruct `write_tools` to run only `execute_write_sql`). Specifically: if we execute non-write calls inside `read_tools` and keep `write_tools` for `execute_write_sql`, a mixed `AIMessage` would still break `ToolNode` `tool_call_id` matching unless handled explicitly. Therefore, in `nodes.py`, implement explicit async tool dispatchers (`read_tools_node`, `write_tools_node`):
    - If `AIMessage` mixes `execute_write_sql` with read tools, reject the mixed batch with `ToolMessage` asking the model to call `execute_write_sql` alone, OR route to `read_tools` for read-only batches and `write_tools` for `execute_write_sql`-only batches. Rejecting mixed read+write in `read_tools` keeps `write_tools` strictly `execute_write_sql`-only!
- **Retry cap (`FR-08`):**
  - `intent_router` resets `retry_count = 0`, `last_sql = None`, `last_sql_kind = None`, `last_sql_status = None`, `last_result = None`, `last_error = None` at the start of every new user turn.
  - Inside `read_tools_node`: each `execute_read_sql` call that fails increments `retry_count` by 1 and sets `last_error` + `last_sql_status = "error"`; each `execute_read_sql` call that succeeds clears `last_error = None`, sets `last_sql_status = "executed"`, and stores `last_result`.
  - If after `read_tools_node`, `retry_count >= max_retries` and `last_error` is set, conditional edge routes to `retry_exhausted_respond`, which produces a clear, polite failure summary without calling any more tools (`END`).
- **HITL Resume Semantics (`FR-10`):**
  - Inspect snapshot via `await graph.aget_state(config)`. Verify `state.next` contains `"write_tools"` and extract the pending `AIMessage` + `execute_write_sql` `tool_call` (`id`, `args["sql"]`).
  - **`approve`:** Stream `graph.astream(None, config, ...)` directly. `write_tools_node` runs `execute_write_query`, appends `ToolMessage`, and returns to `sql_agent` to write the confirmation response.
  - **`edit_approve`:**
    1. Validate `editedSql` immediately via `validate_write_sql(edited_sql)`. On `SqlGuardrailError`, emit SSE `error` event without mutating checkpoint state (keeps interrupt alive so user can fix or reject).
    2. Clone `last_ai_msg` with the **same `id`** and updated `tool_calls[...]["args"]["sql"] = normalized_sql`, call `await graph.aupdate_state(config, {"messages": [updated_ai_msg], "last_sql": normalized_sql, "last_sql_kind": "write", "last_sql_status": "pending"})`.
    3. Stream `graph.astream(None, config, ...)` -> `write_tools_node` executes `normalized_sql`, then `sql_agent` confirms.
  - **`reject`:**
    1. Build `ToolMessage(tool_call_id=tc["id"], name="execute_write_sql", content=f"REJECTED_BY_USER: Operator aborted write operation. Reason: {reason or 'Cancelled by administrator.'} Database was not modified.")`.
    2. Call `await graph.aupdate_state(config, {"messages": [rejection_msg], "last_sql_status": "aborted", "last_error": None}, as_node="write_tools")`.
    3. Stream `graph.astream(None, config, ...)` -> `sql_agent` acknowledges the cancellation gracefully (`TC-04`) without touching `business.db`.

---

### 4.5. FastAPI Endpoints & Contracts (`backend/app/api/`)

#### 1. `GET /api/schema` (`app/api/schema.py`)
- Uses `inspect_table()` & `list_table_names()` from `app/db/schema.py` via `asyncio.to_thread` (or sync `def` route).
- Enriches column metadata with `fkTarget` (parsed from `PRAGMA foreign_key_list("<table>")`) and `note` (for enum/abbreviated columns like `tier_level` and `ord_st_cd` — derived dynamically from DB constraints or schema metadata helper).
- Response model `SchemaTablePayload` (serializing aliases matching `frontend/src/lib/types.ts:92-106`):
  - `tableName: str`
  - `ddl: str`
  - `columns: list[SchemaColumnPayload]` (`name`, `type`, `notnull`, `pk`, `fkTarget?`, `note?`)
  - `sampleRows: list[dict[str, Any]]`
- If `business.db` does not exist yet on disk, returns `503` with `{"detail": "Database not initialized. Run 'make seed'."}` (clean HTTP error, no stack trace).

#### 2. `POST /api/chat/stream` (`app/api/chat.py`)
- Request `ChatStreamRequest`:
  - `thread_id: str` (non-empty)
  - `message: str` (non-empty after `.strip()`)
- Opens SSE stream (`EventSourceResponse` from `sse-starlette`):
  - If `not settings.llm_configured`: immediately yields SSE `error` event (`{"type": "error", "message": "GOOGLE_API_KEY is not configured on the backend server."}`) and closes cleanly.
  - If `not settings.resolved_database_path.is_file()`: immediately yields SSE `error` event (`{"type": "error", "message": "Database file not found. Run 'make seed' to initialize business.db."}`) and closes cleanly.
  - Otherwise emits immediate initial `thinking_step` (`node="intent_router"`, `status="running"`, `label="Analyzing request intent..."`) so `TTFE <= 1.5s` (`NFR-01`), then streams graph updates & answer tokens mapped 1-to-1 to `AgentStreamEvent` (`thinking_step`, `sql_generated`, `sql_result`, `hitl_interrupt`, `answer_delta`, `done`, `error`).
  - Checks `await request.is_disconnected()` between events so cancelled client requests stop graph iteration cleanly.
  - Note on `sql_generated` / `sql_result` emission:
    - When `sql_agent` produces an `execute_read_sql` or `execute_write_sql` tool call, emit `sql_generated` (`status="pending"`, `attempt=retry_count + 1`, `maxAttempts=max_retries`).
    - When `read_tools` finishes `execute_read_sql`: if error -> emit `thinking_step(status="warn", errorMessage=...)` + updated `sql_generated(status="error")`; if success -> emit updated `sql_generated(status="executed")` + `sql_result(columns, rows, rowCount, executionMs)`.
    - When graph stops with `"write_tools"` in `snapshot.next`: emit `thinking_step(node="hitl_gate", status="warn", ...)` + `hitl_interrupt(interruptId=tc["id"], toolName="execute_write_sql", sql=..., summary=...)` and end SSE stream without emitting `done` (or frontend `useAgentStream.ts` keeps `runState` at `"awaiting_approval"` — notice `useAgentStream.ts:209,214` sets `pausedForApproval = true` on `hitl_interrupt` and skips resetting to `"idle"`!).

#### 3. `POST /api/chat/resume` (`app/api/chat/resume.py` / `chat.py`)
- Request `ChatResumeRequest` (`ConfigDict(populate_by_name=True)`):
  - `thread_id: str`
  - `interrupt_id: str`
  - `action: Literal["approve", "reject", "edit_approve"]`
  - `reason: str | None = None`
  - `edited_sql: str | None = Field(default=None, alias="editedSql")`
- Validates pre-conditions BEFORE opening the SSE stream:
  - Thread has no paused `write_tools` interrupt, or `interrupt_id` does not match the pending tool call -> return HTTP `409`.
  - `action == "edit_approve"` with missing/blank `editedSql` -> return HTTP `422`.
  - `action == "edit_approve"` where `validate_write_sql(editedSql)` raises `SqlGuardrailError` -> return HTTP `400` (`detail` explaining the guardrail violation) without mutating the checkpoint, keeping the HITL gate alive so the operator can fix or reject.
  - Missing `GOOGLE_API_KEY` -> return HTTP `503` (or if opening SSE on valid state, emit `error` event).
  - Note: `frontend/src/lib/sseClient.ts` converts non-2xx HTTP responses into `FatalSseError`, surfacing the error cleanly in `useAgentStream.ts`.

#### 4. `GET /api/threads/{thread_id}` (`app/api/chat.py`)
- Reads current LangGraph snapshot via `await graph.aget_state(config)` from `AsyncSqliteSaver` (`checkpoints.db`) — requires **no LLM call** (works even when `GOOGLE_API_KEY` is empty!).
- Returns `ThreadStateResponse`:
  - `threadId: str`
  - `exists: bool`
  - `pendingInterrupt: HitlInterruptPayload | None`
  - `activeSql: SqlMetaPayload | None`
  - `activeResult: QueryResultPayload | None`
  - `messageCount: int`

---

## 5. FastAPI Lifespan & Testability (`backend/app/main.py`, `app/agent/runtime.py`)

- `create_app(settings: Settings | None = None, runtime_factory: ... = None) -> FastAPI`:
  - Uses FastAPI `@asynccontextmanager async def lifespan(application: FastAPI)` to:
    1. Call `configure_langsmith(active_settings)`.
    2. Open `AsyncSqliteSaver.from_conn_string(str(active_settings.resolved_checkpoint_database_path))` (creating parent dir if needed).
    3. Build `AgentRuntime` (holding checkpointer, `db_path`, `settings`, and compiled/lazy graph builder) onto `application.state.agent_runtime`.
    4. Cleanly close the `AsyncSqliteSaver` context on shutdown.
  - Because tests can inject `Settings(_env_file=None, database_path=..., checkpoint_database_path=...)` and an optional fake/scripted chat model dependency override (`get_chat_model`), **every API and LangGraph integration test runs deterministically against real SQLite files in `tmp_path` with zero external API calls**.

---

## 6. Verification Plan

1. **Automated Unit & Integration Tests (Zero-Secret):**
   - `tests/test_config.py` + `tests/test_observability.py`: `checkpoint_database_path`, `max_sql_retries`, LangSmith `os.environ` propagation without secret logging.
   - `tests/test_agent_tools.py`: All 4 tools (`list_tables`, `get_table_schema`, `execute_read_sql`, `execute_write_sql`) against seeded `tmp_path` DB, row caps, error formatting, `mode=ro` enforcement.
   - `tests/test_agent_graph.py`: Real `StateGraph` + real `AsyncSqliteSaver` + scripted fake chat model covering:
     - Chitchat route skips DB tools.
     - Multi-table join query flow (`TC-01`).
     - SQL error reflection & hard cap at `max_retries = 3` (`TC-02` + exhausted case).
     - HITL `interrupt_before=["write_tools"]`: `approve` (`TC-03`), `reject` (`TC-04`, DB untouched), `edit_approve` (runs edited SQL, rejects unsafe DDL edits).
     - Multi-turn memory across invocations with same `thread_id`.
   - `tests/test_schema_api.py` & `tests/test_chat_api.py`: `GET /api/schema` camelCase parity with frontend `SchemaTable`, `POST /api/chat/stream` SSE event ordering & missing-key error event, `POST /api/chat/resume` all 3 HITL actions, `GET /api/threads/{thread_id}` snapshot recovery.
2. **Quality Gate:** `make lint && make test` passes completely with zero warnings/errors.
3. **Live Acceptance (`TC-01`..`TC-04`):** Optional live run with `make seed`, `.env` (`GOOGLE_API_KEY`), `make dev-backend`, `make dev-frontend` in `live` mode.
