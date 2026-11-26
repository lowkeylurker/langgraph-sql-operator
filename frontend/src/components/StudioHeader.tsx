import { Database, Moon, Plus, Sun } from "lucide-react";
import type { HealthStatus, ThemeMode, ThreadSession, TransportMode } from "../lib/types";

export type HealthCheckState =
  | { kind: "loading" }
  | { kind: "connected"; data: HealthStatus }
  | { kind: "error"; message: string };

interface StudioHeaderProps {
  threads: ThreadSession[];
  activeThreadId: string;
  onSelectThread: (threadId: string) => void;
  onNewThread: () => void;
  themeMode: ThemeMode;
  onToggleTheme: () => void;
  transportMode: TransportMode;
  onChangeTransport: (mode: TransportMode) => void;
  health: HealthCheckState;
}

export function StudioHeader({
  threads,
  activeThreadId,
  onSelectThread,
  onNewThread,
  themeMode,
  onToggleTheme,
  transportMode,
  onChangeTransport,
  health,
}: StudioHeaderProps) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-rule bg-paper-2 px-4 py-2.5 lg:px-6">
      <div className="flex items-center gap-3">
        <div className="flex h-9 w-9 items-center justify-center rounded-control border border-rule bg-accent-soft text-accent">
          <Database className="h-4 w-4" aria-hidden="true" />
        </div>
        <div>
          <div className="flex items-center gap-2">
            <h1 className="font-display text-lg font-semibold tracking-tight text-ink">
              QueryGuard
            </h1>
            <span className="rounded-pill border border-rule bg-paper px-2 py-0.5 font-outlier text-xs text-muted">
              business.db · 4 tables
            </span>
          </div>
          <p className="text-xs text-muted">Autonomous Text-to-SQL &amp; HITL Studio</p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="flex items-center gap-1.5">
          <label htmlFor="qg-thread-select" className="sr-only">
            Active thread
          </label>
          <select
            id="qg-thread-select"
            aria-label="Active thread"
            value={activeThreadId}
            onChange={(event) => onSelectThread(event.target.value)}
            className="min-h-9 max-w-52 rounded-control border border-rule bg-paper px-2.5 text-sm text-ink transition-colors hover:border-rule-2"
          >
            {threads.map((thread) => (
              <option key={thread.threadId} value={thread.threadId}>
                {thread.title} ({thread.threadId})
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={onNewThread}
            aria-label="New thread"
            className="inline-flex min-h-9 items-center gap-1.5 rounded-control border border-rule bg-paper px-3 text-sm font-medium text-ink-2 transition-colors hover:bg-paper-3 active:translate-y-px"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>New</span>
          </button>
        </div>

        <div
          role="group"
          aria-label="Agent transport mode"
          className="inline-flex rounded-control border border-rule bg-paper p-0.5"
        >
          <button
            type="button"
            onClick={() => onChangeTransport("demo")}
            className={`min-h-8 rounded-control px-2.5 text-xs font-medium transition-colors ${
              transportMode === "demo"
                ? "bg-accent text-accent-ink"
                : "text-muted hover:text-ink"
            }`}
          >
            Demo
          </button>
          <button
            type="button"
            onClick={() => onChangeTransport("live")}
            className={`min-h-8 rounded-control px-2.5 text-xs font-medium transition-colors ${
              transportMode === "live"
                ? "bg-accent text-accent-ink"
                : "text-muted hover:text-ink"
            }`}
          >
            Live API
          </button>
        </div>

        <span
          className={`inline-flex min-h-9 items-center gap-1.5 rounded-control border px-2.5 font-outlier text-xs ${
            health.kind === "connected"
              ? "border-rule bg-paper text-accent"
              : health.kind === "error"
                ? "border-error bg-error-soft text-error"
                : "border-rule bg-paper text-muted"
          }`}
          title={health.kind === "error" ? health.message : "Backend /api/health status"}
        >
          <span
            className={`h-2 w-2 rounded-pill ${
              health.kind === "connected"
                ? "bg-accent"
                : health.kind === "error"
                  ? "bg-error"
                  : "bg-muted"
            }`}
            aria-hidden="true"
          />
          {health.kind === "connected"
            ? `API ${health.data.status}`
            : health.kind === "error"
              ? "API offline"
              : "Checking API"}
        </span>

        <button
          type="button"
          onClick={onToggleTheme}
          aria-label={themeMode === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          className="inline-flex min-h-9 items-center gap-1.5 rounded-control border border-rule bg-paper px-3 text-sm font-medium text-ink-2 transition-colors hover:bg-paper-3 active:translate-y-px"
        >
          {themeMode === "dark" ? (
            <Sun className="h-4 w-4" aria-hidden="true" />
          ) : (
            <Moon className="h-4 w-4" aria-hidden="true" />
          )}
          <span className="hidden sm:inline">
            {themeMode === "dark" ? "Light" : "Dark"}
          </span>
        </button>
      </div>
    </header>
  );
}
