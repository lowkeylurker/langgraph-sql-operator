# QueryGuard Frontend Studio UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the complete **Emerald Studio** 2-column conversational SQL & HITL governance frontend (`frontend/`) aligned with `DESIGN.md` and `PRD.md`, cleanly decoupled from the yet-to-be-implemented LangGraph backend via a typed `AgentTransport` interface (`live` SSE + `demo` simulator).

**Architecture:** Split `frontend/src/` by responsibility into `lib/` (strict TS domain types, boundary parsers, `fetchEventSource` SSE client, `AgentTransport` with `live` and deterministic `demo` adapters, `localStorage` thread persistence), `hooks/` (`useThemeMode`, `useThreadSession`, `useAgentStream` with `AbortController` cancellation), and `components/` (top `StudioHeader`, left chat/thinking/`ApprovalCard`/composer column, right tabbed `StudioCanvas` with `Data Grid`, `SQL Query`, `Graph Trace`, and `Schema (4)`). Live backend `/api/health` remains connected, while chat/HITL runs on `demo` mode until backend SSE/LangGraph routes are built in a later milestone.

**Tech Stack:** React 19, Vite 6, TypeScript `~5.7.2` (strict), Tailwind CSS v4 (`@tailwindcss/vite`), `@microsoft/fetch-event-source`, `lucide-react`, `react-markdown`, `remark-gfm`, `cnfast`, Vitest 5, `@testing-library/react`, `jsdom`, ESLint 9.

**Spec:** [`DESIGN.md`](../../../DESIGN.md), [`PRD.md`](../../../PRD.md) (FR-01, FR-02, FR-07..FR-13, TC-01..TC-04), and [`AGENTS.md`](../../../AGENTS.md) Section 7.

## Global Constraints

- **Scope boundary:** Do **NOT** create or modify any LangGraph agent modules or chat/HITL endpoints on the backend (`backend/` remains untouched except optional root `Makefile` / `AGENTS.md` doc updates when tests are wired).
- **Package manager:** Use **`yarn` only** in `frontend/` (never generate `package-lock.json` or `pnpm-lock.yaml`).
- **Strict TypeScript (`tsconfig.app.json`):** `strict`, `noUnusedLocals`, `noUnusedParameters`, `noFallthroughCasesInSwitch`, `noUncheckedSideEffectImports`. Never use `any`, `@ts-ignore`, or `@ts-expect-error`.
- **Locked Design System (`DESIGN.md` & `src/tokens.css`):**
  - Use semantic token utilities (`bg-paper`, `bg-paper-2`, `bg-paper-3`, `text-ink`, `text-ink-2`, `text-muted`, `border-rule`, `border-rule-2`, `bg-accent`, `text-accent`, `bg-accent-soft`, `text-accent-ink`, `text-warn`, `bg-warn-soft`, `text-error`, `bg-error-soft`, `bg-code`, `text-code-text`, `rounded-card`, `rounded-control`, `rounded-pill`, `shadow-card`, `font-display`, `font-body`, `font-outlier`).
  - Never use hardcoded hex colors or stock Tailwind palette classes (`bg-slate-*`, `text-emerald-*`, etc.).
  - Support Light and Dark (`[data-mode="dark"]` + `qg-theme-mode` in `localStorage`).
- **Security & XSS:** Never pass model text, SQL strings, or DB cell values to `dangerouslySetInnerHTML`. Render markdown via `react-markdown` + `remark-gfm` with raw HTML disallowed (default safe behavior). Never expose secrets or `VITE_*` API keys.
- **SSE & Async Safety:** Cancel in-flight requests on unmount/new turn via `AbortController`; use `openWhenHidden: true`, validate `response.ok` in `onopen`, and throw fatal non-retriable errors in `onerror`.
- **UI Verification Gate:** `yarn typecheck`, `yarn lint`, `yarn test`, `yarn build`, and `node .agents/skills/hallmark/scripts/sloplint.mjs frontend/index.html frontend/src --scope app` (zero `FAIL`/`REFLEX` findings).

---

## File Map

| Path | Responsibility |
| :--- | :--- |
| `frontend/package.json` | Add `"test": "vitest run"` and `"test:watch": "vitest"` scripts |
| `frontend/vite.config.ts` | Configure Vitest (`environment: "jsdom"`, `setupFiles: "./src/test/setup.ts"`) alongside Vite |
| `frontend/src/test/setup.ts` | Import `@testing-library/jest-dom/vitest` and mock `matchMedia` / `scrollIntoView` defaults |
| `frontend/src/lib/types.ts` | Strict TS contracts, discriminated union `AgentRunState`, SSE event union, boundary validators |
| `frontend/src/lib/storage.ts` | `localStorage` persistence for `ThreadSession` map and active `thread_id` |
| `frontend/src/lib/schemaCatalog.ts` | Canonical 4-table `business.db` metadata (`customers`, `products`, `orders`, `order_items`) |
| `frontend/src/lib/api.ts` | Typed REST client (`fetchHealth`, `fetchSchemaCatalog` with safe fallback) |
| `frontend/src/lib/sseClient.ts` | Reusable `fetchEventSource` POST SSE wrapper with `AbortController` and `FatalSseError` |
| `frontend/src/lib/mockAgentTransport.ts` | Deterministic `AgentTransport` simulator for TC-01..TC-04, self-correction, HITL, chitchat |
| `frontend/src/lib/transport.ts` | `AgentTransport` interface + `createAgentTransport("demo" \| "live")` factory |
| `frontend/src/hooks/useThemeMode.ts` | Light/Dark theme state synced with `document.documentElement.dataset.mode` and `localStorage` |
| `frontend/src/hooks/useThreadSession.ts` | Multi-turn `thread_id` management, persistence across reloads, active canvas state |
| `frontend/src/hooks/useAgentStream.ts` | Orchestrates `AgentTransport`, `AbortController`, streamed thinking steps, SQL results, and HITL resume |
| `frontend/src/components/StudioHeader.tsx` | Top bar: brand mark, `thread_id` selector, `+ New` button, backend health pill, Demo/Live selector, theme toggle |
| `frontend/src/components/ThinkingSteps.tsx` | Collapsible `<details>` live reasoning trace (`FR-11`) with retry/warn & SQL badge states |
| `frontend/src/components/ApprovalCard.tsx` | Inline amber HITL card (`FR-09`, `FR-10`): SQL preview + Approve / Edit & Approve / Reject |
| `frontend/src/components/MessageBubble.tsx` | User & assistant message bubbles with safe `react-markdown` + `remark-gfm`, steps, and inline HITL card |
| `frontend/src/components/ChatComposer.tsx` | Prompt textarea (`Enter` send, `Shift+Enter` newline), TC-01..TC-04 quick prompts, Stop button |
| `frontend/src/components/ChatPane.tsx` | Left studio column (`~40%`): empty-state welcome + scrollable message stream + composer |
| `frontend/src/components/SqlResultTable.tsx` | Structured HTML table (`FR-12`) with `tabular-nums`, null formatting, row count, CSV copy |
| `frontend/src/components/SqlCodeView.tsx` | `--color-code` SQL viewer with copy button, READ/WRITE badge, attempt counter |
| `frontend/src/components/GraphTraceView.tsx` | LangGraph node execution timeline (`intent_router` → `agent` → `tools` → `reflect` / `hitl_gate`) |
| `frontend/src/components/SchemaExplorer.tsx` | Interactive 4-table schema inspector (`DDL`, columns, PK/FK badges, 3 sample rows) |
| `frontend/src/components/StudioCanvas.tsx` | Right studio column (`~60%`) tabbed workspace (`Data Grid`, `SQL Query`, `Graph Trace`, `Schema (4)`) |
| `frontend/src/App.tsx` | Split 2-column Studio composition wiring hooks, transport, header, chat pane, and canvas |

---

### Task 1: Configure Vitest & Testing Library Harness

**Files:**
- Modify: `frontend/package.json`
- Modify: `frontend/vite.config.ts`
- Create: `frontend/src/test/setup.ts`
- Create: `frontend/src/App.test.tsx`

**Interfaces:**
- Produces: `yarn test` command running Vitest in `jsdom` with `@testing-library/jest-dom/vitest` matchers and browser API shims (`matchMedia`, `scrollIntoView`).

- [ ] **Step 1: Add `"test"` and `"test:watch"` scripts to `frontend/package.json`**

Edit `frontend/package.json` `"scripts"`:
```json
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "lint": "eslint .",
    "typecheck": "tsc -b --noEmit",
    "test": "vitest run",
    "test:watch": "vitest",
    "preview": "vite preview"
  },
```

- [ ] **Step 2: Configure Vitest in `frontend/vite.config.ts`**

Note: import `defineConfig` from `"vitest/config"` so TypeScript recognizes the `test` block cleanly in both `tsc -b` and `vite build`:
```ts
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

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
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    clearMocks: true,
  },
});
```

- [ ] **Step 3: Create `frontend/src/test/setup.ts` and smoke test `frontend/src/App.test.tsx`**

`frontend/src/test/setup.ts`:
```ts
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

afterEach(() => {
  cleanup();
});

if (!window.matchMedia) {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = vi.fn();
}
```

`frontend/src/App.test.tsx` (smoke test for current `App.tsx`):
```tsx
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "./App";

describe("App smoke test", () => {
  it("renders QueryGuard Studio heading and checks /api/health", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            status: "ok",
            service: "queryguard-backend",
            environment: "development",
            llm_model: "gemini-2.5-flash",
            llm_configured: false,
            langsmith_enabled: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      ),
    );

    render(<App />);
    expect(screen.getByRole("heading", { name: /QueryGuard Studio/i })).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText(/Connected \(ok\)/i)).toBeInTheDocument();
    });

    vi.unstubAllGlobals();
  });
});
```

- [ ] **Step 4: Run Vitest, typecheck, lint, and build**

Run from `frontend/`:
```bash
yarn test && yarn typecheck && yarn lint && yarn build
```
Expected: 1 passed test, zero TS/ESLint errors, build exits 0.

- [ ] **Step 5: Commit**

```bash
git add frontend/package.json frontend/vite.config.ts frontend/src/test/setup.ts frontend/src/App.test.tsx
git commit -m "chore(frontend): configure Vitest and Testing Library harness"
```

---

### Task 2: Domain Types, Boundary Validators & Thread Storage Helpers

**Files:**
- Create: `frontend/src/lib/types.ts`
- Create: `frontend/src/lib/storage.ts`
- Create: `frontend/src/lib/types.test.ts`
- Create: `frontend/src/lib/storage.test.ts`

**Interfaces:**
- Produces:
  - `HealthStatus`, `ThemeMode`, `TransportMode` (`"demo" | "live"`)
  - `ThinkingStep`, `SqlStatementMeta`, `QueryResultData`, `HitlInterrupt`, `HitlDecision`
  - `AgentRunState` (discriminated union: `"idle" | "streaming" | "awaiting_approval" | "error"`)
  - `AgentStreamEvent` (discriminated union for SSE events)
  - `ChatMessage`, `ThreadSession`, `SchemaTable`, `SchemaColumn`
  - `parseHealthStatus(raw: unknown): HealthStatus`
  - `parseAgentStreamEvent(raw: unknown): AgentStreamEvent`
  - `loadThreadStore()`, `saveThreadStore(store)`, `createNewThread(title?)`

- [ ] **Step 1: Write failing tests for boundary parsers and thread storage**

`frontend/src/lib/types.test.ts`:
```ts
import { describe, expect, it } from "vitest";
import { parseAgentStreamEvent, parseHealthStatus } from "./types";

describe("parseHealthStatus", () => {
  it("parses valid backend health response", () => {
    const parsed = parseHealthStatus({
      status: "ok",
      service: "queryguard-backend",
      environment: "development",
      llm_model: "gemini-2.5-flash",
      llm_configured: false,
      langsmith_enabled: false,
    });
    expect(parsed.status).toBe("ok");
    expect(parsed.llm_model).toBe("gemini-2.5-flash");
  });

  it("throws descriptive error for malformed health response", () => {
    expect(() => parseHealthStatus({ status: "bad" })).toThrow(/Invalid health payload/i);
  });
});

describe("parseAgentStreamEvent", () => {
  it("parses thinking_step and hitl_interrupt events", () => {
    const stepEvent = parseAgentStreamEvent({
      type: "thinking_step",
      step: {
        id: "s1",
        node: "agent",
        label: "Inspecting tables",
        status: "running",
        timestamp: 1000,
      },
    });
    expect(stepEvent.type).toBe("thinking_step");

    const hitlEvent = parseAgentStreamEvent({
      type: "hitl_interrupt",
      interrupt: {
        interruptId: "int-1",
        toolName: "execute_write_sql",
        sql: "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102",
        summary: "Cancel order #102",
      },
    });
    expect(hitlEvent.type).toBe("hitl_interrupt");
  });

  it("rejects unknown SSE event types", () => {
    expect(() => parseAgentStreamEvent({ type: "unknown_event" })).toThrow(/Unknown SSE event/i);
  });
});
```

`frontend/src/lib/storage.test.ts`:
```ts
import { beforeEach, describe, expect, it } from "vitest";
import { createNewThread, loadThreadStore, saveThreadStore } from "./storage";

describe("thread storage", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("creates default thread when storage is empty", () => {
    const store = loadThreadStore();
    expect(store.threads).toHaveLength(1);
    expect(store.activeThreadId).toBe(store.threads[0].threadId);
  });

  it("persists and restores threads and activeThreadId across loads", () => {
    const initial = loadThreadStore();
    const second = createNewThread("Revenue analysis");
    const updated = {
      activeThreadId: second.threadId,
      threads: [second, ...initial.threads],
    };
    saveThreadStore(updated);

    const reloaded = loadThreadStore();
    expect(reloaded.activeThreadId).toBe(second.threadId);
    expect(reloaded.threads.map((t) => t.title)).toContain("Revenue analysis");
  });
});
```

- [ ] **Step 2: Run tests to verify RED**

Run: `cd frontend && yarn test`
Expected: FAIL (`Cannot find module './types'` and `'./storage'`).

- [ ] **Step 3: Implement `frontend/src/lib/types.ts` and `frontend/src/lib/storage.ts`**

`frontend/src/lib/types.ts`:
```ts
export type ThemeMode = "light" | "dark";
export type TransportMode = "demo" | "live";
export type StudioTab = "data" | "sql" | "trace" | "schema";

export interface HealthStatus {
  status: "ok";
  service: string;
  environment: string;
  llm_model: string;
  llm_configured: boolean;
  langsmith_enabled: boolean;
}

export type StepStatus = "running" | "done" | "warn" | "error";

export interface ThinkingStep {
  id: string;
  node: string;
  label: string;
  status: StepStatus;
  detail?: string;
  sql?: string;
  errorMessage?: string;
  timestamp: number;
}

export interface SqlStatementMeta {
  sql: string;
  kind: "read" | "write";
  attempt: number;
  maxAttempts: number;
  status: "pending" | "executed" | "error" | "aborted";
}

export type CellValue = string | number | boolean | null;

export interface QueryResultData {
  columns: string[];
  rows: Array<Record<string, CellValue>>;
  rowCount: number;
  executionMs?: number;
}

export interface HitlInterrupt {
  interruptId: string;
  toolName: "execute_write_sql";
  sql: string;
  summary: string;
}

export type HitlDecision =
  | { action: "approve" }
  | { action: "reject"; reason?: string }
  | { action: "edit_approve"; editedSql: string };

export type AgentRunState =
  | { kind: "idle" }
  | { kind: "streaming"; startedAt: number }
  | { kind: "awaiting_approval"; interrupt: HitlInterrupt }
  | { kind: "error"; message: string };

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: number;
  steps?: ThinkingStep[];
  sqlMeta?: SqlStatementMeta;
  result?: QueryResultData;
  interrupt?: HitlInterrupt;
  hitlOutcome?: "approved" | "rejected" | "edited";
  errorMessage?: string;
}

export interface ThreadSession {
  threadId: string;
  title: string;
  createdAt: number;
  updatedAt: number;
  messages: ChatMessage[];
  activeSql: SqlStatementMeta | null;
  activeResult: QueryResultData | null;
  traceSteps: ThinkingStep[];
  pendingInterrupt: HitlInterrupt | null;
}

export interface ThreadStore {
  activeThreadId: string;
  threads: ThreadSession[];
}

export interface SchemaColumn {
  name: string;
  type: string;
  notnull: boolean;
  pk: boolean;
  fkTarget?: string;
  note?: string;
}

export interface SchemaTable {
  tableName: string;
  ddl: string;
  columns: SchemaColumn[];
  sampleRows: Array<Record<string, CellValue>>;
}

export type AgentStreamEvent =
  | { type: "thinking_step"; step: ThinkingStep }
  | { type: "sql_generated"; sqlMeta: SqlStatementMeta }
  | { type: "sql_result"; result: QueryResultData }
  | { type: "hitl_interrupt"; interrupt: HitlInterrupt }
  | { type: "answer_delta"; delta: string }
  | { type: "done"; summary?: string }
  | { type: "error"; message: string };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function parseHealthStatus(raw: unknown): HealthStatus {
  if (
    !isRecord(raw) ||
    raw.status !== "ok" ||
    typeof raw.service !== "string" ||
    typeof raw.environment !== "string" ||
    typeof raw.llm_model !== "string" ||
    typeof raw.llm_configured !== "boolean" ||
    typeof raw.langsmith_enabled !== "boolean"
  ) {
    throw new Error("Invalid health payload received from backend");
  }
  return {
    status: raw.status,
    service: raw.service,
    environment: raw.environment,
    llm_model: raw.llm_model,
    llm_configured: raw.llm_configured,
    langsmith_enabled: raw.langsmith_enabled,
  };
}

export function parseAgentStreamEvent(raw: unknown): AgentStreamEvent {
  if (!isRecord(raw) || typeof raw.type !== "string") {
    throw new Error("Malformed SSE event payload");
  }

  switch (raw.type) {
    case "thinking_step":
      if (!isRecord(raw.step) || typeof raw.step.id !== "string") {
        throw new Error("Malformed thinking_step payload");
      }
      return raw as unknown as AgentStreamEvent;
    case "sql_generated":
      if (!isRecord(raw.sqlMeta) || typeof raw.sqlMeta.sql !== "string") {
        throw new Error("Malformed sql_generated payload");
      }
      return raw as unknown as AgentStreamEvent;
    case "sql_result":
      if (!isRecord(raw.result) || !Array.isArray(raw.result.columns)) {
        throw new Error("Malformed sql_result payload");
      }
      return raw as unknown as AgentStreamEvent;
    case "hitl_interrupt":
      if (!isRecord(raw.interrupt) || typeof raw.interrupt.sql !== "string") {
        throw new Error("Malformed hitl_interrupt payload");
      }
      return raw as unknown as AgentStreamEvent;
    case "answer_delta":
      if (typeof raw.delta !== "string") {
        throw new Error("Malformed answer_delta payload");
      }
      return { type: "answer_delta", delta: raw.delta };
    case "done":
      return {
        type: "done",
        summary: typeof raw.summary === "string" ? raw.summary : undefined,
      };
    case "error":
      return {
        type: "error",
        message: typeof raw.message === "string" ? raw.message : "Unknown agent error",
      };
    default:
      throw new Error(`Unknown SSE event type: ${raw.type}`);
  }
}
```

`frontend/src/lib/storage.ts`:
```ts
import type { ThreadSession, ThreadStore } from "./types";

const THREAD_STORE_KEY = "qg-threads-v1";

function generateThreadId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `thr_${crypto.randomUUID().slice(0, 8)}`;
  }
  return `thr_${Math.random().toString(36).slice(2, 10)}`;
}

export function createNewThread(title = "New SQL Session"): ThreadSession {
  const now = Date.now();
  return {
    threadId: generateThreadId(),
    title,
    createdAt: now,
    updatedAt: now,
    messages: [],
    activeSql: null,
    activeResult: null,
    traceSteps: [],
    pendingInterrupt: null,
  };
}

export function loadThreadStore(): ThreadStore {
  try {
    const raw = localStorage.getItem(THREAD_STORE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<ThreadStore>;
      if (
        Array.isArray(parsed.threads) &&
        parsed.threads.length > 0 &&
        typeof parsed.activeThreadId === "string"
      ) {
        const hasActive = parsed.threads.some((t) => t.threadId === parsed.activeThreadId);
        return {
          activeThreadId: hasActive ? parsed.activeThreadId : parsed.threads[0].threadId,
          threads: parsed.threads,
        };
      }
    }
  } catch {
    // Corrupted localStorage falls back to a clean default session
  }

  const initialThread = createNewThread();
  const fallbackStore: ThreadStore = {
    activeThreadId: initialThread.threadId,
    threads: [initialThread],
  };
  saveThreadStore(fallbackStore);
  return fallbackStore;
}

export function saveThreadStore(store: ThreadStore): void {
  try {
    localStorage.setItem(THREAD_STORE_KEY, JSON.stringify(store));
  } catch {
    // Ignore storage quota errors in constrained environments
  }
}
```

- [ ] **Step 4: Run tests and checks**

Run: `cd frontend && yarn test && yarn typecheck && yarn lint`
Expected: All tests pass, zero lint/type errors.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/types.ts frontend/src/lib/storage.ts frontend/src/lib/types.test.ts frontend/src/lib/storage.test.ts
git commit -m "feat(frontend): add strict domain types, validators, and thread persistence"
```

---

### Task 3: Schema Catalog, REST Client, SSE Client & `AgentTransport` (`demo` + `live`)

**Files:**
- Modify: `frontend/src/lib/api.ts`
- Create: `frontend/src/lib/schemaCatalog.ts`
- Create: `frontend/src/lib/sseClient.ts`
- Create: `frontend/src/lib/mockAgentTransport.ts`
- Create: `frontend/src/lib/transport.ts`
- Create: `frontend/src/lib/sseClient.test.ts`
- Create: `frontend/src/lib/mockAgentTransport.test.ts`

**Interfaces:**
- Consumes: `types.ts` (`HealthStatus`, `AgentStreamEvent`, `HitlDecision`, `SchemaTable`, `parseHealthStatus`, `parseAgentStreamEvent`).
- Produces:
  - `AgentTransport`:
    ```ts
    export interface AgentTransport {
      readonly mode: TransportMode;
      streamTurn(params: {
        threadId: string;
        prompt: string;
        signal: AbortSignal;
        onEvent: (event: AgentStreamEvent) => void;
      }): Promise<void>;
      resumeInterrupt(params: {
        threadId: string;
        interruptId: string;
        decision: HitlDecision;
        signal: AbortSignal;
        onEvent: (event: AgentStreamEvent) => void;
      }): Promise<void>;
      getSchemaCatalog(signal?: AbortSignal): Promise<SchemaTable[]>;
    }
    ```
  - `createAgentTransport(mode: TransportMode): AgentTransport`

- [ ] **Step 1: Write failing tests for SSE client error handling and `mockAgentTransport` TC-01..TC-04**

`frontend/src/lib/sseClient.test.ts`:
```ts
import { describe, expect, it, vi } from "vitest";
import { FatalSseError, postSseStream } from "./sseClient";

vi.mock("@microsoft/fetch-event-source", () => ({
  fetchEventSource: vi.fn(),
}));

import { fetchEventSource } from "@microsoft/fetch-event-source";

describe("postSseStream", () => {
  it("invokes fetchEventSource with openWhenHidden=true and dispatches parsed events", async () => {
    const mockedFetchEventSource = vi.mocked(fetchEventSource);
    mockedFetchEventSource.mockImplementation(async (_url, options) => {
      await options.onopen?.(new Response(null, { status: 200 }));
      options.onmessage?.({
        id: "1",
        event: "message",
        data: JSON.stringify({ type: "answer_delta", delta: "Hello" }),
      });
      options.onclose?.();
    });

    const received: string[] = [];
    const controller = new AbortController();

    await postSseStream({
      url: "/api/chat/stream",
      body: { thread_id: "thr_1", message: "hi" },
      signal: controller.signal,
      onEvent: (evt) => {
        if (evt.type === "answer_delta") received.push(evt.delta);
      },
    });

    expect(mockedFetchEventSource).toHaveBeenCalledWith(
      "/api/chat/stream",
      expect.objectContaining({ method: "POST", openWhenHidden: true, signal: controller.signal }),
    );
    expect(received).toEqual(["Hello"]);
  });

  it("throws FatalSseError when onopen receives non-OK HTTP status", async () => {
    const mockedFetchEventSource = vi.mocked(fetchEventSource);
    mockedFetchEventSource.mockImplementation(async (_url, options) => {
      await options.onopen?.(new Response(null, { status: 404 }));
    });

    await expect(
      postSseStream({
        url: "/api/chat/stream",
        body: {},
        signal: new AbortController().signal,
        onEvent: () => undefined,
      }),
    ).rejects.toBeInstanceOf(FatalSseError);
  });
});
```

`frontend/src/lib/mockAgentTransport.test.ts`:
```ts
import { describe, expect, it } from "vitest";
import { createMockAgentTransport } from "./mockAgentTransport";
import type { AgentStreamEvent } from "./types";

describe("mockAgentTransport", () => {
  it("simulates TC-02 self-correction from failed status guess to ord_st_cd", async () => {
    const transport = createMockAgentTransport({ stepDelayMs: 0 });
    const events: AgentStreamEvent[] = [];

    await transport.streamTurn({
      threadId: "thr_demo",
      prompt: "Calculate total revenue grouped by order status.",
      signal: new AbortController().signal,
      onEvent: (event) => events.push(event),
    });

    const warnSteps = events.filter(
      (e) => e.type === "thinking_step" && e.step.status === "warn",
    );
    const results = events.filter((e) => e.type === "sql_result");
    expect(warnSteps.length).toBeGreaterThanOrEqual(1);
    expect(results).toHaveLength(1);
    if (results[0].type === "sql_result") {
      expect(results[0].result.columns).toContain("ord_st_cd");
    }
  });

  it("pauses at hitl_interrupt for TC-03 and handles approve + reject", async () => {
    const transport = createMockAgentTransport({ stepDelayMs: 0 });
    const streamEvents: AgentStreamEvent[] = [];

    await transport.streamTurn({
      threadId: "thr_demo",
      prompt: "Customer Nguyen Van A requested to cancel order #102. Update its status to CANCELLED.",
      signal: new AbortController().signal,
      onEvent: (event) => streamEvents.push(event),
    });

    const interruptEvt = streamEvents.find((e) => e.type === "hitl_interrupt");
    expect(interruptEvt).toBeDefined();

    if (interruptEvt?.type === "hitl_interrupt") {
      const rejectEvents: AgentStreamEvent[] = [];
      await transport.resumeInterrupt({
        threadId: "thr_demo",
        interruptId: interruptEvt.interrupt.interruptId,
        decision: { action: "reject" },
        signal: new AbortController().signal,
        onEvent: (event) => rejectEvents.push(event),
      });
      const answer = rejectEvents
        .filter((e) => e.type === "answer_delta")
        .map((e) => (e.type === "answer_delta" ? e.delta : ""))
        .join("");
      expect(answer).toMatch(/aborted|untouched|cancelled/i);
    }
  });
});
```

- [ ] **Step 2: Run tests to verify RED**

Run: `cd frontend && yarn test`
Expected: FAIL (`Cannot find module './sseClient'` and `'./mockAgentTransport'`).

- [ ] **Step 3: Implement `schemaCatalog.ts`, `api.ts`, `sseClient.ts`, `mockAgentTransport.ts`, and `transport.ts`**

`frontend/src/lib/api.ts`:
```ts
import { SCHEMA_CATALOG } from "./schemaCatalog";
import { parseHealthStatus, type HealthStatus, type SchemaTable } from "./types";

export async function fetchHealth(signal?: AbortSignal): Promise<HealthStatus> {
  const response = await fetch("/api/health", { signal });
  if (!response.ok) {
    throw new Error(`Health check failed with HTTP ${response.status}`);
  }
  const data: unknown = await response.json();
  return parseHealthStatus(data);
}

export async function fetchLiveSchemaCatalog(signal?: AbortSignal): Promise<SchemaTable[]> {
  const response = await fetch("/api/schema", { signal });
  if (!response.ok) {
    throw new Error(`Schema endpoint returned HTTP ${response.status}`);
  }
  const data: unknown = await response.json();
  if (!Array.isArray(data)) {
    throw new Error("Invalid schema catalog response");
  }
  return data as SchemaTable[];
}

export function getFallbackSchemaCatalog(): SchemaTable[] {
  return SCHEMA_CATALOG;
}
```

`frontend/src/lib/schemaCatalog.ts` — populate all 4 PRD tables (`customers`, `products`, `orders`, `order_items`) with exact column definitions (`ord_st_cd` annotated), DDL strings, and 3 sample rows matching `backend/app/db/seed.py`.

`frontend/src/lib/sseClient.ts`:
```ts
import { fetchEventSource } from "@microsoft/fetch-event-source";
import { parseAgentStreamEvent, type AgentStreamEvent } from "./types";

export class FatalSseError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "FatalSseError";
  }
}

export async function postSseStream(params: {
  url: string;
  body: unknown;
  signal: AbortSignal;
  onEvent: (event: AgentStreamEvent) => void;
}): Promise<void> {
  await fetchEventSource(params.url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(params.body),
    signal: params.signal,
    openWhenHidden: true,
    async onopen(response) {
      if (!response.ok) {
        throw new FatalSseError(`Stream request failed with HTTP ${response.status}`);
      }
    },
    onmessage(message) {
      if (!message.data) {
        return;
      }
      const parsedJson: unknown = JSON.parse(message.data);
      const event = parseAgentStreamEvent(parsedJson);
      params.onEvent(event);
    },
    onerror(error) {
      if (error instanceof FatalSseError) {
        throw error;
      }
      const msg = error instanceof Error ? error.message : "SSE connection failed";
      throw new FatalSseError(msg);
    },
  });
}
```

`frontend/src/lib/mockAgentTransport.ts` — implement deterministic scenario matcher for:
- **TC-01** (`vip` / `ho chi minh` / `top 3`): `list_tables` → `get_table_schema` → 4-table JOIN `SELECT` → `sql_result` (3 VIP customers + purchased products) + markdown summary.
- **TC-02** (`revenue` / `status` / `ord_st_cd`): `list_tables` → attempt 1 (`SELECT status ...` error `OperationalError: no such column: status`) → `thinking_step` (`status: "warn"`) → `get_table_schema("orders")` → attempt 2 (`SELECT ord_st_cd ...`) → `sql_result` (4 statuses: `DELIVERED`, `SHIPPED`, `PENDING`, `CANCELLED`) + summary.
- **TC-03** (`102` / `cancel` / `update` / `nguyen van a`): `list_tables` → `get_table_schema("orders")` → `sql_generated` (`kind: "write"`) → `hitl_interrupt` (`UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102`).
- **TC-04** (`delete` / `customer id 5` / `cust_id = 5`): `list_tables` → `get_table_schema("orders")` → `sql_generated` (`kind: "write"`) → `hitl_interrupt` (`DELETE FROM orders WHERE cust_id = 5`).
- **Chitchat** (`hello`, `hi`, `what can you do`, etc. when not DB-related): direct `intent_router` (`chitchat_or_out_of_scope`) → `answer_delta` without DB tool steps.
- `resumeInterrupt`: handles `approve`, `edit_approve` (executes `decision.editedSql`), and `reject` (aborts DB write, explains database remains untouched).
- Respects `signal.aborted` before every step and uses abortable `sleep(delayMs, signal)`.

`frontend/src/lib/transport.ts` — exports `AgentTransport` interface and `createAgentTransport(mode: TransportMode)` returning either `createMockAgentTransport()` or the `live` adapter calling `postSseStream("/api/chat/stream", ...)`, `postSseStream("/api/chat/resume", ...)`, and `fetchLiveSchemaCatalog`.

- [ ] **Step 4: Run tests, typecheck, lint**

Run: `cd frontend && yarn test && yarn typecheck && yarn lint`
Expected: All tests pass, zero lint/type errors.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/api.ts frontend/src/lib/schemaCatalog.ts frontend/src/lib/sseClient.ts frontend/src/lib/mockAgentTransport.ts frontend/src/lib/transport.ts frontend/src/lib/sseClient.test.ts frontend/src/lib/mockAgentTransport.test.ts
git commit -m "feat(frontend): add SSE client, schema catalog, and demo/live AgentTransport"
```

---

### Task 4: Custom Hooks (`useThemeMode`, `useThreadSession`, `useAgentStream`)

**Files:**
- Create: `frontend/src/hooks/useThemeMode.ts`
- Create: `frontend/src/hooks/useThreadSession.ts`
- Create: `frontend/src/hooks/useAgentStream.ts`
- Create: `frontend/src/hooks/useAgentStream.test.ts`

**Interfaces:**
- Consumes: `storage.ts`, `transport.ts`, `types.ts`.
- Produces:
  - `useThemeMode()` → `{ themeMode, toggleTheme }`
  - `useThreadSession()` → `{ store, activeThread, selectThread, startNewThread, updateThread }`
  - `useAgentStream({ activeThread, transport, updateThread })` → `{ runState, sendPrompt, resolveInterrupt, cancelStream }`

- [ ] **Step 1: Write failing tests for `useAgentStream`**

`frontend/src/hooks/useAgentStream.test.ts`:
- Test streaming a read query populates assistant message, `traceSteps`, `activeSql`, and `activeResult`, and returns `runState.kind === "idle"`.
- Test HITL flow transitions `runState.kind` from `"streaming"` → `"awaiting_approval"`, then calling `resolveInterrupt({ action: "approve" })` completes and sets `runState.kind === "idle"`.
- Test `cancelStream()` aborts active `AbortController` and resets state cleanly without throwing.

- [ ] **Step 2: Run tests to verify RED**

Run: `cd frontend && yarn test`
Expected: FAIL (`Cannot find module './useAgentStream'`).

- [ ] **Step 3: Implement `useThemeMode.ts`, `useThreadSession.ts`, and `useAgentStream.ts`**

Ensure:
- `useAgentStream` keeps `abortRef = useRef<AbortController | null>(null)` and aborts on unmount (`useEffect(() => () => abortRef.current?.abort(), [])`) and when switching `threadId`.
- `useThreadSession` persists updates via `saveThreadStore` and auto-titles a thread from the first user prompt (truncated cleanly to ~42 chars).

- [ ] **Step 4: Run tests, typecheck, lint**

Run: `cd frontend && yarn test && yarn typecheck && yarn lint`
Expected: All hook tests pass, `react-hooks/exhaustive-deps` clean.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/hooks/useThemeMode.ts frontend/src/hooks/useThreadSession.ts frontend/src/hooks/useAgentStream.ts frontend/src/hooks/useAgentStream.test.ts
git commit -m "feat(frontend): add theme, thread session, and SSE stream hooks"
```

---

### Task 5: Studio Header & Top Navigation Shell

**Files:**
- Create: `frontend/src/components/StudioHeader.tsx`
- Create: `frontend/src/components/StudioHeader.test.tsx`

**Interfaces:**
- Consumes: `types.ts` (`HealthStatus`, `ThemeMode`, `ThreadSession`, `TransportMode`).
- Produces: `StudioHeader` component matching `DESIGN.md`:
  - Left: QueryGuard title + DB indicator badge (`business.db · 4 tables`)
  - Center/Right: `thread_id` `<select>` + `+ New` button, Transport mode toggle (`Demo` / `Live API`), Backend health pill (`/api/health` connected/offline), Light/Dark toggle button.
  - All controls `min-h-9` (`36px`), semantic tokens only (`border-rule`, `bg-paper-2`, `text-ink`, `text-accent`).

- [ ] **Step 1: Write failing tests in `StudioHeader.test.tsx`**
- [ ] **Step 2: Run `yarn test` to verify RED**
- [ ] **Step 3: Implement `StudioHeader.tsx`**
- [ ] **Step 4: Run `yarn test && yarn typecheck && yarn lint` to verify GREEN**
- [ ] **Step 5: Commit**

---

### Task 6: Chat Pane, Collapsible Thinking Steps & Prompt Composer

**Files:**
- Create: `frontend/src/components/ThinkingSteps.tsx`
- Create: `frontend/src/components/MessageBubble.tsx`
- Create: `frontend/src/components/ChatComposer.tsx`
- Create: `frontend/src/components/ChatPane.tsx`
- Create: `frontend/src/components/ThinkingSteps.test.tsx`
- Create: `frontend/src/components/ChatComposer.test.tsx`

**Interfaces:**
- Consumes: `types.ts` (`ChatMessage`, `ThinkingStep`, `AgentRunState`, `HitlDecision`).
- Produces:
  - `ThinkingSteps`: `<details>` collapsible panel with live step count, emerald done check, amber warn icon for SQL reflection retry, error icon, and inline SQL/error preview in `font-outlier`.
  - `MessageBubble`: renders user prompt or assistant markdown (`react-markdown` with `remark-gfm`, no `dangerouslySetInnerHTML`), `ThinkingSteps`, optional `ApprovalCard` slot, and quick link to inspect result in the Studio Canvas.
  - `ChatComposer`: multiline textarea (`Enter` submits, `Shift+Enter` inserts newline), 4 clickable TC-01..TC-04 demo prompt chips when thread is empty (or via compact prompt bar), Send / Stop streaming toggle.
  - `ChatPane`: scrollable message list with empty state guiding Operations Manager / Technical Mentor, pinned composer at bottom.

- [ ] **Step 1: Write failing tests for `ThinkingSteps` (collapsible open/close + retry warn styling) and `ChatComposer` (Enter submit, Shift+Enter newline, Stop button during streaming)**
- [ ] **Step 2: Run `yarn test` to verify RED**
- [ ] **Step 3: Implement `ThinkingSteps.tsx`, `MessageBubble.tsx`, `ChatComposer.tsx`, `ChatPane.tsx`**
- [ ] **Step 4: Run `yarn test && yarn typecheck && yarn lint` to verify GREEN**
- [ ] **Step 5: Commit**

---

### Task 7: Inline HITL Approval Card (`FR-09`, `FR-10`)

**Files:**
- Create: `frontend/src/components/ApprovalCard.tsx`
- Create: `frontend/src/components/ApprovalCard.test.tsx`

**Interfaces:**
- Consumes: `types.ts` (`HitlInterrupt`, `HitlDecision`).
- Produces: `ApprovalCard` component:
  - Amber `--color-warn` / `--color-warn-soft` governance frame with `HITL Approval Required` pill and `execute_write_sql` badge.
  - Read-only `--color-code` SQL preview by default; clicking `Edit SQL` switches to an accessible `<textarea>` (`font-outlier`) pre-populated with `interrupt.sql`.
  - Three explicit actions per PRD FR-10:
    - **Approve** (`bg-accent text-accent-ink`) → calls `onDecision({ action: "approve" })`
    - **Edit & Approve** (switches to edit mode, then **Run Edited SQL** calls `onDecision({ action: "edit_approve", editedSql })` when non-empty)
    - **Reject** (`border-error text-error hover:bg-error-soft`) → calls `onDecision({ action: "reject" })`
  - Shows resolved status badge (`Approved`, `Edited & Approved`, `Rejected`) once decision is finalized.

- [ ] **Step 1: Write failing tests covering Approve, Reject, and Edit & Approve flows (including empty-SQL guard)**
- [ ] **Step 2: Run `yarn test` to verify RED**
- [ ] **Step 3: Implement `ApprovalCard.tsx`**
- [ ] **Step 4: Run `yarn test && yarn typecheck && yarn lint` to verify GREEN**
- [ ] **Step 5: Commit**

---

### Task 8: Right Studio Canvas (`Data Grid`, `SQL Query`, `Graph Trace`, `Schema (4)`)

**Files:**
- Create: `frontend/src/components/SqlResultTable.tsx`
- Create: `frontend/src/components/SqlCodeView.tsx`
- Create: `frontend/src/components/GraphTraceView.tsx`
- Create: `frontend/src/components/SchemaExplorer.tsx`
- Create: `frontend/src/components/StudioCanvas.tsx`
- Create: `frontend/src/components/SqlResultTable.test.tsx`
- Create: `frontend/src/components/StudioCanvas.test.tsx`

**Interfaces:**
- Consumes: `types.ts` (`StudioTab`, `QueryResultData`, `SqlStatementMeta`, `ThinkingStep`, `SchemaTable`).
- Produces:
  - `SqlResultTable`: structured HTML `<table>` (`FR-12`) with sticky header, `tabular-nums` alignment for numeric cells, explicit `NULL` pill styling for `null` values, row count & timing footer, and `Copy CSV` button.
  - `SqlCodeView`: monospace `--color-code` block with `READ` / `WRITE` badge, attempt badge (`Attempt 2/3`), and `Copy SQL` button.
  - `GraphTraceView`: displays LangGraph node sequence (`intent_router` → `agent` → `tools` → `reflect` / `hitl_gate` → `respond`) highlighting active/completed/warn nodes from `traceSteps`.
  - `SchemaExplorer`: renders all 4 tables (`customers`, `products`, `orders`, `order_items`) with column types, `PK`/`FK` indicators, DDL snippet, and 3 sample rows.
  - `StudioCanvas`: accessible `role="tablist"` with 4 tabs (`Data Grid`, `SQL Query`, `Graph Trace`, `Schema (4)`), badge indicators when new results/errors arrive.

- [ ] **Step 1: Write failing tests for `SqlResultTable` (headers, rows, NULL rendering, empty state) and `StudioCanvas` (tab switching across all 4 tabs)**
- [ ] **Step 2: Run `yarn test` to verify RED**
- [ ] **Step 3: Implement all 5 canvas components**
- [ ] **Step 4: Run `yarn test && yarn typecheck && yarn lint` to verify GREEN**
- [ ] **Step 5: Commit**

---

### Task 9: Assemble Split Studio in `App.tsx`, Full Integration Tests, Hallmark Verification & Docs Sync

**Files:**
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/App.test.tsx`
- Modify: `Makefile` (run `yarn test` inside `make test` alongside `yarn build`)
- Modify: `AGENTS.md` (sync `frontend/src/` file layout and implemented status)

**Interfaces:**
- Consumes: `StudioHeader`, `ChatPane`, `StudioCanvas`, `useThemeMode`, `useThreadSession`, `useAgentStream`, `createAgentTransport`, `fetchHealth`.
- Produces: Responsive Split 2-Column Data & SQL Studio (`lg:grid-cols-[minmax(360px,40%)_1fr]` inside `h-dvh` desktop workspace, clean mobile stacking without `overflow-x`).

- [ ] **Step 1: Write comprehensive integration tests in `frontend/src/App.test.tsx`**
  - Renders Split Studio + checks `/api/health` badge.
  - Theme toggle switches `data-mode="dark"` and persists `qg-theme-mode`.
  - TC-01 flow updates chat, thinking steps, and `Data Grid` table.
  - TC-02 flow surfaces amber self-correction step and final `ord_st_cd` aggregation.
  - TC-03 flow freezes on `ApprovalCard`, approves, and renders completion summary.
  - TC-04 flow freezes on `ApprovalCard`, rejects, and confirms database untouched.
  - Reloading preserves `thread_id` messages in `localStorage`.
- [ ] **Step 2: Implement `frontend/src/App.tsx` and update `Makefile` (`test` target runs `yarn test && yarn build`)**
- [ ] **Step 3: Run full verification suite**

Run from repo root:
```bash
make lint && make test && node .agents/skills/hallmark/scripts/sloplint.mjs frontend/index.html frontend/src --scope app
```
Expected:
- `ruff check .` + `ruff format --check .` pass
- `yarn typecheck` + `yarn lint` pass
- `uv run pytest -v` passes
- `yarn test` passes all unit + integration tests
- `yarn build` passes cleanly
- Hallmark `sloplint.mjs` reports zero `FAIL` / `REFLEX` findings

- [ ] **Step 4: Update `AGENTS.md` & `README.md` if needed and commit**

```bash
git add frontend/ Makefile AGENTS.md
git commit -m "feat(frontend): implement Emerald Studio split SQL workspace and HITL UI"
```
