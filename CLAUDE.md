# CLAUDE.md

This file provides guidance to Claude Code when working with code in this repository.

@AGENTS.md

## Claude Code Operating Rules

- **Authoritative requirements & design:** Read `PRD.md` before designing or building new features (align with FR-01..FR-13, NFR-01..NFR-03, TC-01..TC-04) and follow `DESIGN.md` for all UI surfaces, tokens, and Light/Dark modes.
- **Single source of truth:** All repository layout, toolchain constraints (`uv` + Python 3.12, `yarn` Classic, Tailwind v4), security invariants, and backend/frontend clean code conventions live in `AGENTS.md`. Follow them strictly.
- **TDD & verification gate:** Practice test-driven development for backend behavior, run `make lint && make test` after your final edit, and run Hallmark `sloplint.mjs` (`--scope app`) on UI changes.
- **Pre-commit doc sync:** Before committing changes to architecture, layout, dependencies, env vars, API contracts, or design tokens, verify and update `AGENTS.md`, `CLAUDE.md`, `README.md`, and `DESIGN.md` as needed so docs never drift.
- **Safety boundaries:** Never commit `.env` or `*.db`, never expose API keys (`GOOGLE_API_KEY`, `LANGSMITH_API_KEY`) to `frontend/` or HTTP/SSE outputs, and never run destructive git operations (`reset --hard`, force-push) without explicit user approval.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- When graphify-out/graph.json exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- A committed graphify-out/graph.json is rewritten whole on every build, so a large diff to it in a pull request is expected. Do not flag it as churn or suggest skipping the graph rebuild or its hooks.
