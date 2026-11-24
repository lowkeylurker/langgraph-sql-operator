# QueryGuard Codebase Initialization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Initialize a clean, runnable full-stack monorepo boilerplate (`backend/` FastAPI + `frontend/` React + Git + Env + local Makefile) for QueryGuard ready for feature development.

**Architecture:** A two-directory monorepo (`backend/` managed by `uv` on Python 3.12, `frontend/` managed by `yarn` with Vite + React + TypeScript + Tailwind CSS v4) sharing root developer tooling (`.gitignore`, `.env.example`, `Makefile`, `README.md`). Secrets stay strictly server-side in root `.env` loaded via `pydantic-settings`, and Vite proxies `/api` requests to FastAPI on port `8000`.

**Tech Stack:** Python 3.12 (`uv`), FastAPI, `pydantic-settings`, `langchain-google-genai`, `langgraph`, `langsmith`, Ruff, Pytest, `httpx`, Node 24 (`yarn` 1.22), Vite 6, React 19, TypeScript 5.7, Tailwind CSS v4 (`@tailwindcss/vite`), ESLint 9.

**Spec:** `docs/superpowers/specs/2026-11-24-codebase-init-design.md`

## Global Constraints

- Python version pinned to `3.12` via `backend/.python-version` and `requires-python = ">=3.12,<3.13"` in `backend/pyproject.toml` (prevents `uv` from selecting system Python 3.14).
- Package managers: `uv` for `backend/`, `yarn` (Classic 1.22 compatible) for `frontend/`.
- LLM & tracing dependencies pre-installed in backend: `langchain-google-genai`, `langgraph`, `langsmith`.
- Security (PRD NFR-02): API keys (`GOOGLE_API_KEY`, `LANGSMITH_API_KEY`) must stay strictly server-side in gitignored root `.env`; never expose secrets in API responses or frontend bundles.
- Zero-secret boot: Backend must start, serve `GET /api/health`, and pass all tests when `GOOGLE_API_KEY` and `LANGSMITH_API_KEY` are empty.
- Out-of-scope for this plan: SQLite `business.db` seed script, LangGraph graph/tools, SSE streaming, HITL UI, and Dockerfiles.

---

## File Map

| Path | Responsibility |
| :--- | :--- |
| `.gitignore` | Ignore `.env`, `.venv`, `node_modules`, `dist`, `*.db`, Python/tool caches |
| `.env.example` | Server-side environment variable template for Gemini, LangSmith, CORS, DB path |
| `Makefile` | Root convenience targets (`setup`, `dev-backend`, `dev-frontend`, `lint`, `test`) |
| `README.md` | Quickstart guide for local installation, configuration, and running |
| `backend/.python-version` | Pin `uv` Python runtime to `3.12` |
| `backend/pyproject.toml` | `uv` project definition, runtime/dev deps, Ruff & Pytest configuration |
| `backend/app/__init__.py` | Backend application package marker |
| `backend/app/core/__init__.py` | Core module package marker |
| `backend/app/core/config.py` | `ROOT_DIR`, `Settings(BaseSettings)`, `get_settings()` |
| `backend/app/api/__init__.py` | API routers package marker |
| `backend/app/api/health.py` | `HealthResponse` schema and `GET /api/health` router |
| `backend/app/main.py` | `create_app()` FastAPI factory with CORS and module-level `app` |
| `backend/tests/__init__.py` | Test package marker |
| `backend/tests/test_config.py` | Unit tests for `Settings` parsing, defaults, and derived properties |
| `backend/tests/test_health.py` | Smoke & contract tests for `GET /api/health` and CORS middleware |
| `frontend/package.json` | Yarn manifest and scripts (`dev`, `build`, `lint`, `typecheck`, `preview`) |
| `frontend/tsconfig.json` | Root TypeScript project references |
| `frontend/tsconfig.app.json` | Strict TypeScript config for `src/` |
| `frontend/tsconfig.node.json` | TypeScript config for `vite.config.ts` |
| `frontend/vite.config.ts` | Vite config with React, Tailwind v4 plugin, and `/api` proxy |
| `frontend/eslint.config.js` | ESLint 9 flat config for React + TypeScript |
| `frontend/index.html` | HTML entry point titled `QueryGuard` |
| `frontend/src/index.css` | Tailwind CSS v4 entry (`@import "tailwindcss";`) |
| `frontend/src/main.tsx` | React 19 root mount |
| `frontend/src/lib/api.ts` | `HealthStatus` type and `fetchHealth()` helper |
| `frontend/src/App.tsx` | Minimal QueryGuard status page querying `/api/health` |

---

### Task 1: Initialize Git Repository & Root Configuration

**Files:**
- Create: `.gitignore`
- Create: `.env.example`

**Interfaces:**
- Consumes: Existing `PRD.md` and `docs/superpowers/` spec & plan files.
- Produces: Initialized `main` git branch, `.gitignore` rules, and `.env.example` keys (`APP_ENV`, `BACKEND_HOST`, `BACKEND_PORT`, `CORS_ORIGINS`, `GOOGLE_API_KEY`, `GEMINI_MODEL`, `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`, `DATABASE_PATH`).

- [ ] **Step 1: Initialize git repository on `main` branch**

Run:
```bash
git init -b main
```
Expected: `Initialized empty Git repository in .../langgraph-sql-operator/.git/`

- [ ] **Step 2: Create `.gitignore`**

Write `.gitignore`:
```gitignore
# Environment & secrets
.env
.env.*
!.env.example

# Python / uv
__pycache__/
*.py[cod]
*$py.class
.venv/
.pytest_cache/
.ruff_cache/
.mypy_cache/
*.egg-info/
dist/
build/

# Database artifacts
*.db
*.db-journal
*.db-shm
*.db-wal
data/

# Frontend / Node / Yarn
node_modules/
frontend/dist/
frontend/.vite/
yarn-error.log
*.tsbuildinfo

# Editor & OS
.DS_Store
.vscode/
.idea/
*.swp
```

- [ ] **Step 3: Create `.env.example`**

Write `.env.example`:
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

# SQLite Database path (relative to repository root; used in DB phase)
DATABASE_PATH=data/business.db
```

- [ ] **Step 4: Verify ignore rules for secrets and database files**

Run:
```bash
git check-ignore -v .env backend/.env data/business.db backend/.venv frontend/node_modules
```
Expected: Every path is reported as ignored by `.gitignore`, exit code `0`.

- [ ] **Step 5: Commit repository baseline**

Run:
```bash
git add .gitignore .env.example PRD.md docs/
git commit -m "chore: initialize repository baseline and env template"
```
Expected: Clean commit on branch `main`.

---

### Task 2: Scaffold Backend Project Configuration & Settings Module

**Files:**
- Create: `backend/.python-version`
- Create: `backend/pyproject.toml`
- Create: `backend/app/__init__.py`
- Create: `backend/app/core/__init__.py`
- Create: `backend/app/core/config.py`
- Create: `backend/tests/__init__.py`
- Test: `backend/tests/test_config.py`

**Interfaces:**
- Consumes: `.env.example` variable names (`APP_ENV`, `BACKEND_HOST`, `BACKEND_PORT`, `CORS_ORIGINS`, `GOOGLE_API_KEY`, `GEMINI_MODEL`, `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`, `DATABASE_PATH`).
- Produces:
  - `backend/app/core/config.py`:
    - `ROOT_DIR: Path`
    - `class Settings(BaseSettings)` with properties `cors_origins_list: list[str]`, `llm_configured: bool`, `langsmith_enabled: bool`, `resolved_database_path: Path`
    - `get_settings() -> Settings` (LRU-cached)

- [ ] **Step 1: Pin Python 3.12 and create `backend/pyproject.toml`**

Write `backend/.python-version`:
```text
3.12
```

Write `backend/pyproject.toml`:
```toml
[project]
name = "queryguard-backend"
version = "0.1.0"
description = "QueryGuard autonomous Text-to-SQL and database action backend"
requires-python = ">=3.12,<3.13"
dependencies = [
    "fastapi>=0.115.0",
    "uvicorn[standard]>=0.34.0",
    "pydantic-settings>=2.7.0",
    "langchain-google-genai>=2.1.0",
    "langgraph>=0.3.0",
    "langsmith>=0.3.0",
]

[dependency-groups]
dev = [
    "pytest>=8.3.0",
    "httpx>=0.28.0",
    "ruff>=0.9.0",
]

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]

[tool.ruff]
target-version = "py312"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]
```

- [ ] **Step 2: Install backend dependencies with `uv sync`**

Run:
```bash
cd backend && uv sync
```
Expected: `uv` resolves Python 3.12, creates `backend/.venv` and `backend/uv.lock`, and installs all runtime & dev packages with exit code `0`.

Verify Python version inside `.venv`:
```bash
cd backend && uv run python --version
```
Expected: `Python 3.12.x`

- [ ] **Step 3: Create empty package markers and write failing `backend/tests/test_config.py`**

Create empty files:
- `backend/app/__init__.py`
- `backend/app/core/__init__.py`
- `backend/tests/__init__.py`

Write `backend/tests/test_config.py`:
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


def test_settings_parses_multiple_cors_origins_and_flags():
    settings = Settings(
        _env_file=None,
        cors_origins="http://localhost:5173, http://127.0.0.1:5173 , ",
        google_api_key="test-key",
        langsmith_tracing=True,
        langsmith_api_key="ls-key",
        database_path="/tmp/custom.db",
    )

    assert settings.cors_origins_list == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    assert settings.llm_configured is True
    assert settings.langsmith_enabled is True
    assert settings.resolved_database_path == Path("/tmp/custom.db")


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

- [ ] **Step 4: Run test to verify it fails**

Run:
```bash
cd backend && uv run pytest tests/test_config.py -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.config'`.

- [ ] **Step 5: Implement `backend/app/core/config.py`**

Write `backend/app/core/config.py`:
```python
from functools import lru_cache
from pathlib import Path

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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
```

- [ ] **Step 6: Run tests and Ruff checks**

Run:
```bash
cd backend && uv run pytest tests/test_config.py -v && uv run ruff check . && uv run ruff format --check .
```
Expected: All 4 tests PASS; Ruff check & format exit `0`.

- [ ] **Step 7: Commit backend project setup and config module**

Run:
```bash
git add backend/.python-version backend/pyproject.toml backend/uv.lock backend/app/__init__.py backend/app/core/ backend/tests/__init__.py backend/tests/test_config.py
git commit -m "feat(backend): scaffold uv project and pydantic settings"
```
Expected: Clean commit.

---

### Task 3: Implement FastAPI App Factory & Health Endpoint

**Files:**
- Create: `backend/app/api/__init__.py`
- Create: `backend/app/api/health.py`
- Create: `backend/app/main.py`
- Test: `backend/tests/test_health.py`

**Interfaces:**
- Consumes: `Settings` and `get_settings` from `app.core.config`.
- Produces:
  - `backend/app/api/health.py`:
    - `class HealthResponse(BaseModel)` (`status`, `service`, `environment`, `llm_model`, `llm_configured`, `langsmith_enabled`)
    - `router: APIRouter` with `GET /api/health`
  - `backend/app/main.py`:
    - `create_app(settings: Settings | None = None) -> FastAPI`
    - `app: FastAPI` (ASGI entrypoint for `uvicorn app.main:app`)

- [ ] **Step 1: Write failing `backend/tests/test_health.py`**

Create empty `backend/app/api/__init__.py`.

Write `backend/tests/test_health.py`:
```python
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_health_endpoint_returns_expected_contract_without_secrets():
    settings = Settings(_env_file=None)
    client = TestClient(create_app(settings=settings))

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "queryguard-backend",
        "environment": "development",
        "llm_model": "gemini-2.5-flash",
        "llm_configured": False,
        "langsmith_enabled": False,
    }


def test_health_endpoint_reflects_configured_flags_without_leaking_keys():
    secret_gemini = "super-secret-google-key"
    secret_langsmith = "super-secret-langsmith-key"
    settings = Settings(
        _env_file=None,
        app_env="staging",
        gemini_model="gemini-2.5-pro",
        google_api_key=secret_gemini,
        langsmith_tracing=True,
        langsmith_api_key=secret_langsmith,
    )
    client = TestClient(create_app(settings=settings))

    response = client.get("/api/health")

    assert response.status_code == 200
    assert secret_gemini not in response.text
    assert secret_langsmith not in response.text
    assert response.json() == {
        "status": "ok",
        "service": "queryguard-backend",
        "environment": "staging",
        "llm_model": "gemini-2.5-pro",
        "llm_configured": True,
        "langsmith_enabled": True,
    }


def test_cors_allows_configured_frontend_origin():
    settings = Settings(_env_file=None, cors_origins="http://localhost:5173")
    client = TestClient(create_app(settings=settings))

    response = client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
```

- [ ] **Step 2: Run test to verify it fails**

Run:
```bash
cd backend && uv run pytest tests/test_health.py -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'app.main'`.

- [ ] **Step 3: Implement `backend/app/api/health.py` and `backend/app/main.py`**

Write `backend/app/api/health.py`:
```python
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings, get_settings

router = APIRouter(prefix="/api", tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "queryguard-backend"
    environment: str
    llm_model: str
    llm_configured: bool
    langsmith_enabled: bool


@router.get("/health", response_model=HealthResponse)
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(
        environment=settings.app_env,
        llm_model=settings.gemini_model,
        llm_configured=settings.llm_configured,
        langsmith_enabled=settings.langsmith_enabled,
    )
```

Write `backend/app/main.py`:
```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.core.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    active_settings = settings or get_settings()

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
    return application


app = create_app()
```

- [ ] **Step 4: Run full backend test suite and Ruff checks**

Run:
```bash
cd backend && uv run pytest -v && uv run ruff check . && uv run ruff format --check .
```
Expected: All 7 tests PASS (`test_config.py` + `test_health.py`); Ruff check & format exit `0`.

- [ ] **Step 5: Commit FastAPI app and health endpoint**

Run:
```bash
git add backend/app/api/ backend/app/main.py backend/tests/test_health.py
git commit -m "feat(backend): add FastAPI app factory, CORS, and health endpoint"
```
Expected: Clean commit.

---

### Task 4: Scaffold Frontend Vite + React + TypeScript + Tailwind CSS v4 Boilerplate

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/tsconfig.json`
- Create: `frontend/tsconfig.app.json`
- Create: `frontend/tsconfig.node.json`
- Create: `frontend/vite.config.ts`
- Create: `frontend/eslint.config.js`
- Create: `frontend/index.html`
- Create: `frontend/src/index.css`
- Create: `frontend/src/main.tsx`
- Create: `frontend/src/lib/api.ts`
- Create: `frontend/src/App.tsx`

**Interfaces:**
- Consumes: `GET /api/health` contract from Task 3 (`status`, `service`, `environment`, `llm_model`, `llm_configured`, `langsmith_enabled`).
- Produces:
  - `frontend/src/lib/api.ts`: `interface HealthStatus`, `fetchHealth(signal?: AbortSignal): Promise<HealthStatus>`
  - Yarn scripts: `dev`, `build`, `lint`, `typecheck`, `preview`.

- [ ] **Step 1: Create `frontend/package.json` and TypeScript/Vite/ESLint configs**

Write `frontend/package.json`:
```json
{
  "name": "queryguard-frontend",
  "private": true,
  "version": "0.1.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "lint": "eslint .",
    "typecheck": "tsc -b --noEmit",
    "preview": "vite preview"
  },
  "dependencies": {
    "react": "^19.0.0",
    "react-dom": "^19.0.0"
  },
  "devDependencies": {
    "@eslint/js": "^9.21.0",
    "@tailwindcss/vite": "^4.0.0",
    "@types/react": "^19.0.0",
    "@types/react-dom": "^19.0.0",
    "@vitejs/plugin-react": "^4.3.4",
    "eslint": "^9.21.0",
    "eslint-plugin-react-hooks": "^5.1.0",
    "eslint-plugin-react-refresh": "^0.4.19",
    "globals": "^15.15.0",
    "tailwindcss": "^4.0.0",
    "typescript": "~5.7.2",
    "typescript-eslint": "^8.24.0",
    "vite": "^6.2.0"
  }
}
```

Write `frontend/tsconfig.json`:
```json
{
  "files": [],
  "references": [
    { "path": "./tsconfig.app.json" },
    { "path": "./tsconfig.node.json" }
  ]
}
```

Write `frontend/tsconfig.app.json`:
```json
{
  "compilerOptions": {
    "tsBuildInfoFile": "./node_modules/.tmp/tsconfig.app.tsbuildinfo",
    "target": "ES2020",
    "useDefineForClassFields": true,
    "lib": ["ES2020", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "skipLibCheck": true,
    "moduleResolution": "bundler",
    "allowImportingTsExtensions": true,
    "isolatedModules": true,
    "moduleDetection": "force",
    "noEmit": true,
    "jsx": "react-jsx",
    "strict": true,
    "noUnusedLocals": true,
    "noUnusedParameters": true,
    "noFallthroughCasesInSwitch": true,
    "noUncheckedSideEffectImports": true
  },
  "include": ["src"]
}
```

Write `frontend/tsconfig.node.json`:
```json
{
  "compilerOptions": {
    "tsBuildInfoFile": "./node_modules/.tmp/tsconfig.node.tsbuildinfo",
    "target": "ES2022",
    "lib": ["ES2023"],
    "module": "ESNext",
    "skipLibCheck": true,
    "moduleResolution": "bundler",
    "allowImportingTsExtensions": true,
    "isolatedModules": true,
    "moduleDetection": "force",
    "noEmit": true,
    "strict": true,
    "noUnusedLocals": true,
    "noUnusedParameters": true,
    "noFallthroughCasesInSwitch": true,
    "noUncheckedSideEffectImports": true
  },
  "include": ["vite.config.ts"]
}
```

Write `frontend/vite.config.ts`:
```ts
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
});
```

Write `frontend/eslint.config.js`:
```js
import js from "@eslint/js";
import globals from "globals";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist"] },
  {
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    files: ["**/*.{ts,tsx}"],
    languageOptions: {
      ecmaVersion: 2020,
      globals: globals.browser,
    },
    plugins: {
      "react-hooks": reactHooks,
      "react-refresh": reactRefresh,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "react-refresh/only-export-components": [
        "warn",
        { allowConstantExport: true },
      ],
    },
  },
);
```

- [ ] **Step 2: Create HTML entry, Tailwind CSS, API client, and minimal `App.tsx`**

Write `frontend/index.html`:
```html
<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>QueryGuard</title>
  </head>
  <body class="bg-slate-950 text-slate-100 antialiased">
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

Write `frontend/src/index.css`:
```css
@import "tailwindcss";
```

Write `frontend/src/main.tsx`:
```tsx
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./index.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
```

Write `frontend/src/lib/api.ts`:
```ts
export interface HealthStatus {
  status: "ok";
  service: string;
  environment: string;
  llm_model: string;
  llm_configured: boolean;
  langsmith_enabled: boolean;
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthStatus> {
  const response = await fetch("/api/health", { signal });
  if (!response.ok) {
    throw new Error(`Health check failed with HTTP ${response.status}`);
  }
  return (await response.json()) as HealthStatus;
}
```

Write `frontend/src/App.tsx`:
```tsx
import { useCallback, useEffect, useState } from "react";
import { fetchHealth, type HealthStatus } from "./lib/api";

type ConnectionState =
  | { kind: "loading" }
  | { kind: "connected"; data: HealthStatus }
  | { kind: "error"; message: string };

export default function App() {
  const [state, setState] = useState<ConnectionState>({ kind: "loading" });

  const loadHealth = useCallback(async (signal?: AbortSignal) => {
    setState({ kind: "loading" });
    try {
      const data = await fetchHealth(signal);
      setState({ kind: "connected", data });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        return;
      }
      const message =
        error instanceof Error ? error.message : "Unable to reach backend";
      setState({ kind: "error", message });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadHealth(controller.signal);
    return () => controller.abort();
  }, [loadHealth]);

  return (
    <main className="flex min-h-screen items-center justify-center p-6">
      <section className="w-full max-w-lg rounded-2xl border border-slate-800 bg-slate-900/80 p-8 shadow-xl">
        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-xs font-semibold tracking-widest text-emerald-400 uppercase">
              LangGraph SQL Operator
            </p>
            <h1 className="mt-1 text-2xl font-bold text-white">QueryGuard</h1>
          </div>
          <button
            type="button"
            onClick={() => void loadHealth()}
            className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-sm font-medium text-slate-200 transition hover:bg-slate-700"
          >
            Refresh
          </button>
        </div>

        <p className="mt-3 text-sm text-slate-400">
          Boilerplate initialized. Backend connectivity status:
        </p>

        <div className="mt-6 rounded-xl border border-slate-800 bg-slate-950/70 p-4 text-sm">
          {state.kind === "loading" && (
            <p className="text-slate-300">Checking /api/health...</p>
          )}

          {state.kind === "error" && (
            <div className="space-y-1">
              <p className="font-semibold text-rose-400">Backend Offline</p>
              <p className="text-slate-400">{state.message}</p>
            </div>
          )}

          {state.kind === "connected" && (
            <dl className="grid grid-cols-2 gap-y-2.5 text-slate-300">
              <dt className="text-slate-500">Status</dt>
              <dd className="font-semibold text-emerald-400">
                Connected ({state.data.status})
              </dd>

              <dt className="text-slate-500">Environment</dt>
              <dd>{state.data.environment}</dd>

              <dt className="text-slate-500">Gemini Model</dt>
              <dd className="font-mono text-xs">{state.data.llm_model}</dd>

              <dt className="text-slate-500">Gemini API Key</dt>
              <dd>
                {state.data.llm_configured ? "Configured" : "Not configured"}
              </dd>

              <dt className="text-slate-500">LangSmith Tracing</dt>
              <dd>{state.data.langsmith_enabled ? "Enabled" : "Disabled"}</dd>
            </dl>
          )}
        </div>
      </section>
    </main>
  );
}
```

- [ ] **Step 3: Install frontend dependencies with `yarn install`**

Run:
```bash
cd frontend && yarn install
```
Expected: `yarn.lock` generated and all dependencies installed cleanly with exit code `0`.

- [ ] **Step 4: Run typecheck, lint, and production build verification**

Run:
```bash
cd frontend && yarn typecheck && yarn lint && yarn build
```
Expected: TypeScript strict check passes, ESLint reports 0 errors/warnings, Vite outputs production bundle to `frontend/dist/`.

- [ ] **Step 5: Commit frontend boilerplate**

Run:
```bash
git add frontend/package.json frontend/yarn.lock frontend/tsconfig.json frontend/tsconfig.app.json frontend/tsconfig.node.json frontend/vite.config.ts frontend/eslint.config.js frontend/index.html frontend/src/
git commit -m "feat(frontend): scaffold Vite React TypeScript Tailwind v4 boilerplate"
```
Expected: Clean commit (note `frontend/dist/` is gitignored).

---

### Task 5: Add Root Developer Tooling (`Makefile`, `README.md`) & End-to-End Smoke Verification

**Files:**
- Create: `Makefile`
- Create: `README.md`

**Interfaces:**
- Consumes: `backend/` (`uv`, `uvicorn`, `pytest`, `ruff`) and `frontend/` (`yarn`, `vite`, `tsc`, `eslint`).
- Produces: Root `Makefile` targets (`setup`, `dev-backend`, `dev-frontend`, `lint`, `test`) and `README.md` quickstart documentation.

- [ ] **Step 1: Create root `Makefile`**

Write `Makefile` (ensure command lines use literal tab indentation):
```makefile
.PHONY: setup dev-backend dev-frontend lint test

setup:
	cd backend && uv sync
	cd frontend && yarn install

dev-backend:
	cd backend && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	cd frontend && yarn dev

lint:
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd frontend && yarn typecheck && yarn lint

test:
	cd backend && uv run pytest -v
	cd frontend && yarn build
```

- [ ] **Step 2: Create `README.md`**

Write `README.md`:
```markdown
# QueryGuard (`langgraph-sql-operator`)

Autonomous Text-to-SQL & Database Action Agent built with **FastAPI**, **LangGraph**, **Google Gemini**, and **React**.

See [PRD.md](./PRD.md) for product requirements.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (manages Python 3.12 automatically)
- Node.js 20+ and [Yarn](https://classic.yarnpkg.com/)

## Quickstart

1. Copy the environment template and fill in your server-side keys when ready:
   ```bash
   cp .env.example .env
   ```

2. Install backend and frontend dependencies:
   ```bash
   make setup
   ```

3. Run the backend and frontend in separate terminals:
   ```bash
   make dev-backend
   make dev-frontend
   ```
   - Backend API: `http://localhost:8000/api/health`
   - Frontend UI: `http://localhost:5173` (proxies `/api` to `:8000`)

## Quality Checks

```bash
make lint
make test
```
```

- [ ] **Step 3: Run `make lint` and `make test`**

Run:
```bash
make lint && make test
```
Expected: Backend Ruff + Pytest (7 passed) and Frontend typecheck + ESLint + build all exit `0`.

- [ ] **Step 4: Run live backend health smoke check**

Run:
```bash
bash -c '
  cd backend
  uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/qg_smoke.log 2>&1 &
  SERVER_PID=$!
  trap "kill $SERVER_PID 2>/dev/null || true" EXIT
  for _ in $(seq 1 20); do
    if curl -sf http://127.0.0.1:8000/api/health; then
      echo ""
      exit 0
    fi
    sleep 0.25
  done
  cat /tmp/qg_smoke.log
  exit 1
'
```
Expected: Prints JSON containing `"status":"ok"` and `"service":"queryguard-backend"`, then cleanly stops the server and exits `0`.

- [ ] **Step 5: Commit `Makefile` and `README.md` and verify clean git status**

Run:
```bash
git add Makefile README.md
git commit -m "chore: add root Makefile and README quickstart"
git status
```
Expected: `nothing to commit, working tree clean` on branch `main`.
