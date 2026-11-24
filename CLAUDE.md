# CLAUDE.md

This file provides guidance to Claude Code when working with code in this repository.

@AGENTS.md

## Claude Code Operating Rules

- **Authoritative requirements:** Read `PRD.md` before designing or building new features; align every change with FR-01..FR-13, NFR-01..NFR-03, and TC-01..TC-04.
- **Single source of truth:** All repository layout, toolchain constraints (`uv` + Python 3.12, `yarn` Classic, Tailwind v4), security invariants, and backend/frontend clean code conventions live in `AGENTS.md`. Follow them strictly.
- **TDD & verification gate:** Practice test-driven development for backend behavior and run `make lint && make test` after your final edit before reporting completion.
- **Safety boundaries:** Never commit `.env` or `*.db`, never expose API keys (`GOOGLE_API_KEY`, `LANGSMITH_API_KEY`) to `frontend/` or HTTP/SSE outputs, and never run destructive git operations (`reset --hard`, force-push) without explicit user approval.
