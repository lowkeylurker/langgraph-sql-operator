.PHONY: setup seed seed-reset dev-backend dev-frontend lint test

setup:
	cd backend && uv sync
	cd frontend && yarn install

seed:
	cd backend && uv run python -m app.db.seed

seed-reset:
	cd backend && uv run python -m app.db.seed --reset

dev-backend:
	cd backend && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	cd frontend && yarn dev

lint:
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd frontend && yarn typecheck && yarn lint

test:
	cd backend && uv run pytest -v
	cd frontend && yarn test && yarn build
