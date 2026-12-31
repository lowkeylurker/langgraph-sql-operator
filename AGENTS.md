# AGENTS.md

Guidance for AI coding agents working in **QueryGuard (`langgraph-sql-operator`)**.

---

## 1. Project Overview & Current State

QueryGuard is an autonomous **Text-to-SQL & Database Action Agent** built with **FastAPI**, **LangGraph**, **LangChain (`langchain-google-genai`)**, **SQLite**, and **React**. Read [`PRD.md`](./PRD.md) before designing or implementing any new feature.

### Current Implementation Status
- **Implemented:**
  - Root tooling & docs: `.gitignore`, `.gitattributes`, `.env.example`, `Makefile`, `README.md`, `CLAUDE.md`, `DESIGN.md` (locked **Emerald Studio** dual-mode design system), `.graphifyignore`, `skills-lock.json`.
  - Agent tooling: Hallmark & Graphify installed project-locally in `.agents/` and `.claude/` (plus git `post-commit` / `post-checkout` / `post-merge` / `post-rewrite` hooks for AST graph rebuilds).
  - Backend (`backend/`):
    - Core & lifecycle: `uv` project pinned to Python `3.12`, `pydantic-settings` config (`app/core/config.py` with `database_path`, `checkpoint_database_path`, `max_sql_retries`), LangSmith SDK env propagation (`app/core/observability.py` -> `configure_langsmith()`), and FastAPI app factory (`app/main.py`) with CORS and `AsyncSqliteSaver` lifespan (`data/checkpoints.db`).
    - SQLite data layer (`app/db/`): read-only/read-write connections (`connection.py`), schema inspection (`schema.py`), idempotent seed CLI (`seed.py` -> `data/business.db`), SQL guardrails (`guardrails.py`), and read/write executors (`executor.py`).
    - LangGraph agent (`app/agent/`): `AgentState`, `RouteDecision`, `EditReviewDecision` (`state.py`), router/SQL/edit-review prompts (`prompts.py`), 4 decoupled DB tools (`tools.py`: `list_tables`, `get_table_schema`, `execute_read_sql`, `execute_write_sql`), graph nodes & conditional routing with `max_retries = 3` reflection cap (`nodes.py`), compiled `StateGraph` with `interrupt_before=["write_tools"]` HITL gate (`graph.py`), and `AgentRuntime` dual-mode SSE streaming (`stream_mode=["updates", "messages"]` for answer-only token streaming plus `running -> done` step IDs), edited-SQL business-rule review (`review_edited_write`), resume validation, and thread snapshot inspection (`runtime.py`).
    - HTTP & SSE API (`app/api/`): `GET /api/health` (`health.py`), `GET /api/schema` (`schema.py`), and `POST /api/chat/stream`, `POST /api/chat/resume`, `GET /api/threads/{thread_id}` (`chat.py`).
    - Dependencies & checks: `langgraph`, `langchain-google-genai`, `langgraph-checkpoint-sqlite`, `aiosqlite`, `sse-starlette`, Ruff + Pytest suite.
  - Frontend (`frontend/`): `yarn` + Vite 6 + React 19 + TypeScript 5.7 (strict) + Tailwind CSS v4 (`@tailwindcss/vite`) with locked Emerald Studio OKLCH tokens (`src/tokens.css`, `src/base.css`, `src/index.css`, Light/Dark `[data-mode="dark"]`), ESLint 9 flat config, `@tanstack/react-query`, `axios`, `@microsoft/fetch-event-source`, `react-router-dom`, `lucide-react`, `react-markdown`, `remark-gfm`, `cnfast`, Vitest + Testing Library suite (`yarn test`), `/api` dev proxy to `:8000`, typed `AgentTransport` (`demo` + `live` SSE), custom accessible UI primitives (`components/ui/Select.tsx`, `components/ui/Disclosure.tsx`), resizable Split 2-Column SQL Studio UI (`useSplitPane`, `StudioHeader`, `ChatPane`, `ThinkingSteps`, `ApprovalCard`, `StudioCanvas`, `SqlChartView`), and debounced `localStorage` thread persistence (`useThreadSession`).
- **Live runtime prerequisites:**
  - Run `make seed` to create `data/business.db` before querying `/api/schema` or running live SQL tasks, and set `GOOGLE_API_KEY` (plus optional `LANGSMITH_*` keys) in root `.env` to enable live Gemini turns.

---

## 2. Repository Layout

```text
langgraph-sql-operator/
├── .env.example                    # Server-side env template (copy to .env locally)
├── .gitattributes                  # Registers graphify merge driver for graph.json
├── .gitignore                      # Ignores .env, .venv, node_modules, dist, *.db, data/, .superpowers/, graphify-out/, .hallmark/
├── .graphifyignore                 # Excludes .agents/, .claude/, .superpowers/, skills-lock.json from graph indexing
├── .agents/                        # Project-local Hallmark skill + Graphify rules/workflows (Antigravity)
├── .claude/                        # Project-local Graphify skill/hooks + Hallmark symlink (Claude Code)
├── CLAUDE.md                       # Claude Code guidance (imports AGENTS.md)
├── DESIGN.md                       # Locked Emerald Studio design system (Light + Dark, Split SQL Studio)
├── Makefile                        # setup, seed, seed-reset, dev-backend, dev-frontend, lint, test
├── PRD.md                          # Product Requirements Document (authoritative scope)
├── README.md                       # Local quickstart & doc links
├── skills-lock.json                # Installed skill lockfile
├── docs/superpowers/               # Design specs and implementation plans
├── backend/
│   ├── .python-version             # Pins uv runtime to 3.12
│   ├── pyproject.toml              # Dependencies, pytest config, ruff rules
│   ├── uv.lock                     # Locked Python dependency graph
│   ├── app/
│   │   ├── main.py                 # create_app() factory, AsyncSqliteSaver lifespan & ASGI entrypoint
│   │   ├── core/
│   │   │   ├── config.py           # ROOT_DIR, Settings(BaseSettings), get_settings()
│   │   │   └── observability.py    # configure_langsmith() env propagation
│   │   ├── db/                     # SQLite connections (mode=ro/rw), schema, seed, SQL guardrails, read/write executors
│   │   ├── agent/                  # AgentState, prompts, 4 DB tools, nodes, compiled StateGraph, SSE/HITL AgentRuntime
│   │   └── api/
│   │       ├── health.py           # HealthResponse & GET /api/health
│   │       ├── schema.py           # SchemaTablePayload & GET /api/schema
│   │       └── chat.py             # SSE POST /api/chat/stream, POST /api/chat/resume, GET /api/threads/{thread_id}
│   └── tests/
│       ├── test_agent_graph.py
│       ├── test_agent_tools.py
│       ├── test_chat_api.py
│       ├── test_config.py
│       ├── test_db.py
│       ├── test_db_execution.py
│       ├── test_health.py
│       ├── test_observability.py
│       └── test_schema_api.py
└── frontend/
    ├── index.html                  # Loads Rethink Sans, Figtree, JetBrains Mono + pre-paint qg-theme-mode script
    ├── package.json                # Yarn scripts: dev, build, lint, typecheck, test, preview
    ├── yarn.lock
    ├── tsconfig.json               # Project references
    ├── tsconfig.app.json           # Strict TS config for src/
    ├── tsconfig.node.json          # Strict TS config for vite.config.ts
    ├── vite.config.ts              # React + Tailwind v4 + Vitest + /api -> localhost:8000 proxy
    ├── eslint.config.js            # ESLint 9 flat config
    └── src/
        ├── tokens.css              # Locked Emerald Studio OKLCH tokens (@theme static + :root + [data-mode="dark"])
        ├── base.css                # Layered base rules (overflow-x: clip, focus-visible, reduced motion)
        ├── index.css               # Hallmark stamp + Tailwind v4 + tokens.css + base.css layer(base)
        ├── main.tsx                # React 19 root mount
        ├── vite-env.d.ts           # Vite client types (required for strict CSS imports)
        ├── test/setup.ts           # Vitest + Testing Library jsdom setup
        ├── lib/                    # Typed API/SSE client, schema catalog, storage, and AgentTransport (demo + live)
        ├── hooks/                  # useThemeMode, useThreadSession, useAgentStream, useSplitPane
        ├── components/             # StudioHeader, ChatPane, ThinkingSteps, ApprovalCard, StudioCanvas, DataGrid/Chart/SQL/Trace/Schema, ui/{Select,Disclosure}
        └── App.tsx
```

---

## 3. Toolchain & Environment Constraints

- **Backend (`backend/`):**
  - Package manager: **`uv` only** (do not introduce `pip`, `poetry`, or `requirements.txt`).
  - Python runtime: **`>=3.12,<3.13`** pinned via `backend/.python-version` (`3.12`) to prevent `uv` from using system Python 3.14 (which can break wheel builds for `langgraph` / `langchain-google-genai`).
  - Add runtime deps with `cd backend && uv add <pkg>`, dev deps with `cd backend && uv add --dev <pkg>`.
- **Frontend (`frontend/`):**
  - Package manager: **`yarn` only** (compatible with Yarn Classic 1.22; never generate `package-lock.json` or `pnpm-lock.yaml`).
  - Stack: React 19, Vite 6, TypeScript `~5.7.2` (strict), Tailwind CSS v4 via `@tailwindcss/vite` (CSS-first config — do not add legacy `tailwind.config.js` unless required), ESLint 9 flat config.
- **Zero-secret boot:** The app and test suite MUST start, pass `GET /api/health`, and pass unit/integration tests even when `GOOGLE_API_KEY` and `LANGSMITH_API_KEY` are empty.

---

## 4. Common Commands

Run from repository root:
- `make setup` — install backend (`uv sync`) and frontend (`yarn install`) dependencies.
- `make seed` — initialize and seed `data/business.db` idempotently (`make seed-reset` drops and re-seeds).
- `make dev-backend` — run FastAPI dev server on `http://0.0.0.0:8000` (`--reload`).
- `make dev-frontend` — run Vite dev server on `http://localhost:5173` (proxies `/api` to `:8000`).
- `make lint` — run `ruff check .`, `ruff format --check .`, `yarn typecheck`, and `yarn lint`.
- `make test` — run `uv run pytest -v`, `yarn test`, and `yarn build`.

Targeted commands:
- Format backend: `cd backend && uv run ruff format .`
- Run specific backend test: `cd backend && uv run pytest tests/test_health.py -v`
- Frontend typecheck only: `cd frontend && yarn typecheck`

---

## 5. PRD Invariants & Security Boundaries

All future features must preserve these non-negotiable rules from `PRD.md`:

1. **Server-side secrets only (NFR-02):**
   - `GOOGLE_API_KEY` and `LANGSMITH_API_KEY` live strictly in gitignored root `.env`.
   - Never log raw API keys, return them in HTTP/SSE payloads, or expose them to `frontend/` via `VITE_*` variables.
2. **Intent routing (FR-01, FR-02):**
   - Classify incoming messages via structured output into `chitchat_or_out_of_scope` (respond directly without DB tools) vs `database_task`.
3. **4 decoupled DB tools with strict permissions (FR-03..FR-06, NFR-02):**
   - `list_tables` & `get_table_schema` (DDL + 3 sample rows) are read-only metadata tools.
   - `execute_read_sql`: must programmatically reject mutating/DDL keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `ATTACH`, `PRAGMA` write, multi-statement `;` abuse) **AND** connect via SQLite read-only URI (`file:<path>?mode=ro`, `uri=True`) for OS/driver-level defense-in-depth.
   - `execute_write_sql`: executes `INSERT` / `UPDATE` / `DELETE` only after passing the HITL approval gate.
4. **Self-correction cap (FR-07, FR-08):**
   - Catch SQLite errors from `execute_read_sql`, return the error traceback as a `ToolMessage`, and cap retries at **`max_retries = 3`** per user turn before terminating gracefully.
5. **HITL governance (FR-09, FR-10):**
   - LangGraph execution MUST pause (`interrupt_before`) before executing `execute_write_sql`.
   - UI/API must support **Approve**, **Reject** (inject rejection into state; DB untouched), and **Edit & Approve** (run `validate_write_sql()` guardrails, then `review_edited_write` via `EditReviewDecision` to compare against the user request and business rules — re-interrupting with the reviewer's `reason` if confirmation is needed before execution).
6. **Observability & persistence (FR-11..FR-13, NFR-01, NFR-03):**
   - Stream intermediate graph node transitions over SSE (`TTFE <= 1.5s`), streaming text tokens only for final answers (`stream_mode=["updates", "messages"]`).
   - Persist graph state and conversation history by `thread_id`.
   - Note for LangSmith: `Settings` reads `LANGSMITH_*` onto Python attributes, while the `langsmith` SDK reads `os.environ` directly — `configure_langsmith()` (`app/core/observability.py`, called in `create_app()` lifespan) propagates enabled LangSmith settings into `os.environ` (including optional `LANGSMITH_ENDPOINT`, and keeping `LANGSMITH_PROJECT` mutually exclusive with `LANGSMITH_AGENT_ID`/`LANGSMITH_AGENT_ENVIRONMENT` to avoid `EnvAddressError`).
7. **Mock DB schema (`business.db`):**
   - `customers(cust_id, full_name, email, city, tier_level, created_at)`
   - `products(prod_id, prod_name, category, unit_price, stock_qty)`
   - `orders(ord_id, cust_id, ord_date, ord_st_cd, total_amt)` — intentionally abbreviated `ord_st_cd` (`PENDING`, `SHIPPED`, `DELIVERED`, `CANCELLED`) to test schema discovery & TC-02 self-correction.
   - `order_items(item_id, ord_id, prod_id, quantity, subtotal)`

---

## 6. Backend Clean Code Rules & Conventions (Python / FastAPI / LangGraph)

### Architecture & Module Boundaries
- **Layered separation inside `backend/app/`:**
  - `app/core/` — configuration (`config.py`), LangSmith observability (`observability.py`), logging, lifecycle wiring.
  - `app/api/` — HTTP/SSE FastAPI routers and Pydantic request/response schemas only. No raw SQL, LLM prompts, or LangGraph node logic inside route handlers.
  - `app/db/` — SQLite connection helpers, schema inspection, SQL guardrails, read/write execution, seed script.
  - `app/agent/` — LangGraph state (`TypedDict`/`BaseModel`), prompts, 4 DB tools, router/agent/reflection nodes, compiled graph, and checkpointed `AgentRuntime`.
- **No circular imports:** Dependency direction flows `api -> agent/db -> core` (never `core -> api/agent`).
- **App factory pattern:** Always register new routers, middleware, and lifespan hooks inside `create_app(settings: Settings | None = None)` in `backend/app/main.py`. Check `if settings is not None:` explicitly rather than truthiness.

### FastAPI, Pydantic & Configuration
- **Ruff `B008` compliance:** Always use `Annotated` for FastAPI dependencies:
  ```python
  settings: Annotated[Settings, Depends(get_settings)]
  ```
- **Explicit schemas:** Every endpoint must define typed Pydantic v2 `BaseModel` request/response models (never return untyped `dict` payloads for structured contracts).
- **Environment lists:** Keep comma-separated `.env` fields as `str` on `Settings` (like `cors_origins: str`) with a `@property` parser (`cors_origins_list`) to avoid `pydantic-settings` JSON decode failures on plain strings.
- **Path resolution:** Resolve repo-relative paths against `ROOT_DIR` (`Path(__file__).resolve().parents[3]` from `app/core/config.py`) so commands work identically whether run from repo root or `backend/`.
- **Async vs sync discipline:** Use `def` (not `async def`) for synchronous/blocking SQLite or sync SDK routes so FastAPI runs them in the threadpool instead of blocking the event loop; use `async def` + non-blocking streams (`astream_events` / `astream`) for SSE endpoints.

### SQLite, Tools & Error Handling
- **Parameterized queries for internal/app queries:** Always use `?` placeholders when building app-level SQL (e.g., schema inspection, seeding, checkpoint metadata); never format user input into SQL strings.
- **Deterministic SQL guardrails:** Validate read-only SQL before execution (strip comments/whitespace, require single statement, allow `SELECT` / `WITH ... SELECT` only, block write/DDL/pragma/attach keywords) **plus** open SQLite with `sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)`.
- **Resource safety:** Always manage SQLite connections and cursors with `contextlib.closing` / `with sqlite3.connect(...) as conn:` and explicit timeouts/row factories so connections never leak.
- **No silent exception swallowing:** Never write `except Exception: pass`. Catch specific exceptions (`sqlite3.Error`, `ValueError`, `ValidationError`), convert expected tool execution errors into structured `ToolMessage` feedback for LangGraph reflection, and map boundary errors to clean HTTP status codes (`400`, `404`, `422`, `500` without leaking stack traces or secrets).
- **Focused, small functions:** Keep LangGraph nodes, tools, and helpers single-purpose with shallow nesting and early returns. Extract shared SQL formatting/sanitization helpers rather than duplicating validation logic.

### Python Style & Testing
- Follow `backend/pyproject.toml`: Python 3.12 type syntax (`str | None`, `list[str]`, `dict[str, Any]`), line length `<= 100`, Ruff lint rules `E, F, I, UP, B`.
- **TDD & test isolation:**
  - Never rely on a developer's local `.env` in unit/integration tests. Construct `Settings(_env_file=None, ...)` and inject via `create_app(settings=...)` (which uses `dependency_overrides`).
  - Use temporary `tmp_path` SQLite files for DB and checkpointer tests — never mutate a shared/committed database during `pytest`.
  - Mock LLM calls deterministically in unit tests; keep real behavior tested for SQL validation, graph routing, retry limits, and HITL state transitions.

---

## 7. Frontend Clean Code Rules & Conventions (React / TypeScript / Tailwind v4)

### TypeScript & Contracts
- **Strict typing always:** `tsconfig.app.json` enforces `strict`, `noUnusedLocals`, `noUnusedParameters`, `noFallthroughCasesInSwitch`, and `noUncheckedSideEffectImports`.
  - Never use `any`, `@ts-ignore`, or `@ts-expect-error` to silence compiler errors. Prefer `unknown` + type narrowing or explicit interfaces.
  - Keep `frontend/src/vite-env.d.ts` (`/// <reference types="vite/client" />`) intact so CSS side-effect imports remain type-safe.
- **1-to-1 API contract parity:** Keep TypeScript interfaces in `frontend/src/lib/` synchronized with backend Pydantic response schemas and SSE event payloads. Validate unexpected response shapes at API boundaries rather than blindly trusting unparsed JSON as API features grow.
- **Model UI state with discriminated unions:** Represent async/agent/HITL lifecycle states explicitly (e.g., `{ kind: "loading" } | { kind: "streaming" } | { kind: "awaiting_approval" } | { kind: "error"; message: string }`) instead of loosely coupled boolean flags (`isLoading`, `isError`, `isPending`).

### Component Architecture & Hooks
- **Split by responsibility:**
  - `src/lib/` — pure API/SSE clients, types, formatters, storage helpers (no JSX).
  - `src/hooks/` — stateful chat/SSE/session hooks (`useAgentStream`, `useThreadSession`, `useThemeMode`).
  - `src/components/` — focused presentational/interactive UI units (`StudioHeader`, `ChatPane`, `ThinkingSteps`, `ApprovalCard`, `StudioCanvas`, `SqlResultTable`, `SqlCodeView`, `GraphTraceView`, `SchemaExplorer`).
- **Keep components concise and readable:** Extract sub-components or custom hooks before a component grows unwieldy or mixes SSE parsing with JSX rendering.
- **Request cancellation & race-condition safety:**
  - Always pass `AbortSignal` to `fetch` calls triggered in `useEffect` and abort on unmount.
  - For user-triggered actions (Refresh, Send, Approve/Reject), track the active `AbortController` in a `useRef` (cancelling stale requests) or disable duplicate triggers while in flight.
  - For SSE streaming, use `@microsoft/fetch-event-source` (`fetchEventSource`) so `POST` JSON requests work cleanly with `AbortController` `signal` cancellation, explicit `onopen` status validation, `openWhenHidden: true` (to avoid unexpected stream restarts on tab switches), and non-retrying `onerror` handling for fatal errors.
- **ESLint compliance:** Respect `eslint-plugin-react-hooks` (exhaustive dependencies) and `eslint-plugin-react-refresh` (keep non-component utilities/types out of `.tsx` component files when they trigger fast-refresh warnings).

### Styling, Design System & Security (UI)
- **Locked design system (`DESIGN.md`):** Follow `DESIGN.md` (Emerald Studio: Split 2-column Data & SQL Studio, dual Light/Dark modes via `[data-mode="dark"]` and `qg-theme-mode` in `localStorage`, `Rethink Sans` / `Figtree` / `JetBrains Mono`).
- **Tailwind CSS v4 & Hallmark tokens:** Use the semantic tokens exported from `src/tokens.css` (`@theme static`) via utility classes (`bg-paper`, `bg-paper-2`, `text-ink`, `text-accent`, `text-warn`, `text-error`, `border-rule`, `rounded-card`, `rounded-control`, `font-display`, `font-outlier`) instead of hardcoded hex values or stock Tailwind palette colors (`bg-slate-*`, `text-emerald-*`). Keep the Hallmark stamp at the top of `src/index.css` and keep `src/base.css` inside `layer(base)`.
- **UI quality verification:** When adding or modifying UI pages/components, run Hallmark `node .agents/skills/hallmark/scripts/sloplint.mjs frontend/index.html frontend/src --scope app` and ensure zero `FAIL`/`REFLEX` findings.
- **XSS safety:** Render natural language answers, SQL strings, and SQL result cells through React JSX text escaping (or `react-markdown` + `remark-gfm` with raw HTML disabled) — never pass model output or database cell values into `dangerouslySetInnerHTML`.
- **Same-origin dev proxy:** Always call `/api/...` relative paths from the frontend so Vite's proxy (`frontend/vite.config.ts`) routes requests cleanly without hardcoding `http://localhost:8000` in `src/`.

---

## 8. Workflow, Verification & Git Hygiene

- **Before writing feature code:** Check `PRD.md` for requirements and `DESIGN.md` for UI structure/tokens, then follow TDD (write failing test -> verify RED -> implement minimal code -> verify GREEN).
- **Before claiming work is complete:** Always run `make lint && make test` from repo root and observe zero warnings/errors. Never claim tests pass without running them after the final edit.
- **Documentation sync check before commit:** Before every commit that changes architecture, directory structure, dependencies, API contracts, environment variables, commands, or design tokens, check `AGENTS.md`, `CLAUDE.md`, `README.md`, and `DESIGN.md` and update any outdated sections so documentation stays in sync with the codebase.
- **Knowledge graph sync:** The git `post-commit` hook rebuilds `graphify-out/` automatically for code commits; run `graphify update .` manually if you need fresh graph context mid-session.
- **YAGNI & minimal diffs:** Build only what the current task/requirement asks for; avoid speculative abstractions or unrelated refactors.
- **Git hygiene:**
  - Never commit `.env`, `.env.*` (except `.env.example`), `*.db`, `data/`, `.venv/`, `node_modules/`, `frontend/dist/`, `.superpowers/`, `graphify-out/`, or `.hallmark/`.
  - Use Conventional Commits (`feat(backend): ...`, `feat(frontend): ...`, `fix(...): ...`, `docs: ...`, `chore: ...`).
