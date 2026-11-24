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
