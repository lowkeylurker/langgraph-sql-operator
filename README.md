# QueryGuard (`langgraph-sql-operator`)

Autonomous Text-to-SQL & Database Action Agent built with **FastAPI**, **LangGraph**, **Google Gemini**, and **React**.

See [PRD.md](./PRD.md) for product requirements, [DESIGN.md](./DESIGN.md) for the Emerald Studio UI design system, and [AGENTS.md](./AGENTS.md) for engineering conventions.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (manages Python 3.12 automatically)
- Node.js 20+ and [Yarn](https://classic.yarnpkg.com/)

## Quickstart

1. Copy the environment template and fill in your server-side keys when ready:
   ```bash
   cp .env.example .env
   ```
   Optional LangSmith tracing supports either `LANGSMITH_PROJECT` **or** agent address (`LANGSMITH_AGENT_ID` + `LANGSMITH_AGENT_ENVIRONMENT`), plus `LANGSMITH_ENDPOINT` for regional/self-hosted instances. (The backend keeps project and agent address mutually exclusive in `os.environ` to satisfy LangSmith SDK rules.)

2. Install backend and frontend dependencies and initialize the mock SQLite database (`data/business.db` must be seeded before running `/api/schema` or live queries):
   ```bash
   make setup
   make seed
   ```
   (Use `make seed-reset` to drop and re-seed `data/business.db` cleanly. LangGraph thread checkpoints are persisted automatically to `data/checkpoints.db`.)

3. Run the backend and frontend in separate terminals:
   ```bash
   make dev-backend
   make dev-frontend
   ```
   - Backend API: `http://localhost:8000/api/health` (also serves `/api/schema`, `POST /api/chat/stream`, `POST /api/chat/resume`, and `GET /api/threads/{thread_id}`)
   - Frontend UI: `http://localhost:5173` (proxies `/api` to `:8000`)

## Quality Checks

```bash
make lint
make test
```
