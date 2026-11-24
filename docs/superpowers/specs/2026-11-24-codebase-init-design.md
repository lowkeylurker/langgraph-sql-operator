# QueryGuard Codebase Initialization Design Spec

**Date:** 2026-11-24
**Project:** QueryGuard (`langgraph-sql-operator`)
**Status:** Approved
**Scope:** Minimal codebase initialization & configuration boilerplate (`backend/` + `frontend/` + Git + Env + local dev tooling)

---

## 1. Purpose & Scope

### In-Scope
Initialize a clean, runnable full-stack monorepo foundation for QueryGuard based on [PRD.md](../../../PRD.md):
- Git repository setup (`main` branch), `.gitignore`, and server-side `.env.example`.
- **Backend** (`backend/`): Python 3.12 managed by `uv`, FastAPI app factory with CORS, `pydantic-settings` configuration for Google Gemini + LangSmith, `GET /api/health` endpoint, Ruff linting/formatting, and Pytest smoke tests.
- **Frontend** (`frontend/`): `yarn` + Vite + React + TypeScript (strict) + Tailwind CSS v4 (`@tailwindcss/vite`), ESLint flat config, Vite `/api` proxy to backend, and a minimal status shell verifying backend connectivity.
- **Root developer workflow**: `Makefile` (`setup`, `dev-backend`, `dev-frontend`, `lint`, `test`) and `README.md`.

### Explicitly Out-of-Scope
- SQLite `business.db` schema creation and seed scripts (deferred to next milestone).
- LangGraph state machine, intent router, database tools, self-correction loop, and HITL interrupts (deferred to next milestone).
- SSE chat streaming endpoints and conversational/approval UI components (deferred to next milestone).
- Dockerfiles and `docker-compose.yml`.

---

## 2. Global Constraints

- **Python version:** `>=3.12,<3.13` pinned via `backend/.python-version` (`3.12`) so `uv` provisions/uses Python 3.12 rather than system Python 3.14 (avoids wheel incompatibilities for `langgraph` / `langchain-google-genai`).
- **Backend package manager & tooling:** `uv`, FastAPI, `pydantic-settings`, `ruff`, `pytest`, `httpx`.
- **LLM & tracing libraries pre-installed:** `langchain-google-genai`, `langgraph`, `langsmith`.
- **Frontend package manager & tooling:** `yarn` (compatible with Yarn 1.22 Classic), Vite 6, React 19, TypeScript 5.7 (strict), Tailwind CSS v4 (`@tailwindcss/vite`), ESLint 9 flat config.
- **Security (PRD NFR-02):** All API keys (`GOOGLE_API_KEY`, `LANGSMITH_API_KEY`) must stay strictly server-side in root `.env` (gitignored). Frontend must never read root `.env` or expose secrets.
- **Zero-secret startup:** Backend must boot and pass `/api/health` and unit tests even when `GOOGLE_API_KEY` and `LANGSMITH_API_KEY` are empty strings.

---

## 3. Repository Layout

```text
langgraph-sql-operator/
├── .gitignore
├── .env.example
├── Makefile
├── PRD.md
├── README.md
├── docs/
│   └── superpowers/
│       ├── specs/
│       │   └── 2026-11-24-codebase-init-design.md
│       └── plans/
│           └── 2026-11-24-codebase-init.md
├── backend/
│   ├── .python-version
│   ├── pyproject.toml
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   └── config.py
│   │   └── api/
│   │       ├── __init__.py
│   │       └── health.py
│   └── tests/
│       ├── __init__.py
│       ├── test_config.py
│       └── test_health.py
└── frontend/
    ├── package.json
    ├── tsconfig.json
    ├── tsconfig.app.json
    ├── tsconfig.node.json
    ├── vite.config.ts
    ├── eslint.config.js
    ├── index.html
    └── src/
        ├── main.tsx
        ├── index.css
        ├── lib/
        │   └── api.ts
        └── App.tsx
```

Empty placeholder directories for future features (`agent/`, `db/`, `tools/`, `components/`) are intentionally omitted to uphold YAGNI and keep boundaries clean until those features are designed.

---

## 4. Backend Design

### 4.1. Configuration (`backend/app/core/config.py`)
- Computes `ROOT_DIR = Path(__file__).resolve().parents[3]` (resolving to the repository root regardless of the current working directory).
- `Settings(BaseSettings)` loads from `(ROOT_DIR / ".env", ROOT_DIR / "backend" / ".env")` with `env_file_encoding="utf-8"` and `extra="ignore"`.
- Fields:
  - `app_env: str = "development"`
  - `backend_host: str = "0.0.0.0"`
  - `backend_port: int = 8000`
  - `cors_origins: str = "http://localhost:5173"` (comma-separated string to avoid `pydantic-settings` JSON decoding issues on plain `.env` strings)
  - `google_api_key: str = ""`
  - `gemini_model: str = "gemini-2.5-flash"`
  - `langsmith_tracing: bool = False`
  - `langsmith_api_key: str = ""`
  - `langsmith_project: str = "queryguard-dev"`
  - `database_path: str = "data/business.db"`
- Derived properties:
  - `cors_origins_list -> list[str]`: splits `cors_origins` on `,`, strips whitespace, drops empty entries.
  - `llm_configured -> bool`: `bool(self.google_api_key.strip())`.
  - `langsmith_enabled -> bool`: `self.langsmith_tracing and bool(self.langsmith_api_key.strip())`.
  - `resolved_database_path -> Path`: returns `Path(self.database_path)` if absolute, else `(ROOT_DIR / self.database_path).resolve()`.
- Cached accessor `get_settings() -> Settings` decorated with `@lru_cache(maxsize=1)`.

### 4.2. Health Endpoint (`backend/app/api/health.py`)
- Router prefix: `/api`, tag: `["health"]`.
- `HealthResponse(BaseModel)`:
  ```json
  {
    "status": "ok",
    "service": "queryguard-backend",
    "environment": "development",
    "llm_model": "gemini-2.5-flash",
    "llm_configured": false,
    "langsmith_enabled": false
  }
  ```
- Route `GET /api/health` injects `settings: Settings = Depends(get_settings)` and returns `HealthResponse`. Raw API keys are never included in the response.

### 4.3. Application Factory (`backend/app/main.py`)
- `create_app(settings: Settings | None = None) -> FastAPI`:
  - Uses provided `settings` or calls `get_settings()`.
  - If custom `settings` is passed, sets `app.dependency_overrides[get_settings] = lambda: active_settings` for clean testability.
  - Registers `CORSMiddleware` using `active_settings.cors_origins_list`, `allow_credentials=True`, `allow_methods=["*"]`, `allow_headers=["*"]`.
  - Includes `health_router`.
- Module-level `app = create_app()` for `uvicorn app.main:app --reload`.

---

## 5. Frontend Design

### 5.1. Tooling & Proxy (`frontend/vite.config.ts`)
- Plugins: `@vitejs/plugin-react` and `@tailwindcss/vite`.
- Dev server on port `5173` with proxy rule:
  - `/api` -> `http://localhost:8000` (`changeOrigin: true`).

### 5.2. API Client (`frontend/src/lib/api.ts`)
- Interface `HealthStatus` matching `HealthResponse` 1-to-1:
  ```ts
  export interface HealthStatus {
    status: "ok";
    service: string;
    environment: string;
    llm_model: string;
    llm_configured: boolean;
    langsmith_enabled: boolean;
  }
  ```
- `fetchHealth(signal?: AbortSignal): Promise<HealthStatus>`: fetches `/api/health`, validates `response.ok`, and returns parsed JSON or throws a descriptive `Error`.

### 5.3. Minimal Shell (`frontend/src/App.tsx`)
- Tailwind CSS v4 styled status page for **QueryGuard**.
- Fetches `/api/health` on mount (with `AbortController` cleanup) and displays:
  - Connection status badge (`Connected` / `Checking...` / `Backend Offline`)
  - Environment & configured Gemini model
  - Boolean indicators for `GOOGLE_API_KEY` configured & LangSmith tracing active
  - A manual `Refresh` button to re-check backend health.

---

## 6. Developer Tooling & Verification

### Root `Makefile`
- `make setup`: runs `cd backend && uv sync` and `cd frontend && yarn install`.
- `make dev-backend`: runs `cd backend && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000`.
- `make dev-frontend`: runs `cd frontend && yarn dev`.
- `make lint`: runs backend `ruff check .` + `ruff format --check .`, and frontend `yarn typecheck` + `yarn lint`.
- `make test`: runs backend `uv run pytest -v` and frontend `yarn build`.

### Verification Criteria
Initialization is complete when:
1. `git status` is clean on branch `main`, and `.env` / `*.db` / `.venv` / `node_modules` are ignored.
2. `cd backend && uv run pytest -v` passes all config and health tests.
3. `cd backend && uv run ruff check . && uv run ruff format --check .` exits 0.
4. `cd frontend && yarn typecheck && yarn lint && yarn build` exits 0.
5. Starting the backend locally serves `GET http://127.0.0.1:8000/api/health` with HTTP 200 and valid JSON payload.
