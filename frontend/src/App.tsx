import { useCallback, useEffect, useRef, useState } from "react";
import { fetchHealth, type HealthStatus } from "./lib/api";

type ConnectionState =
  | { kind: "loading" }
  | { kind: "connected"; data: HealthStatus }
  | { kind: "error"; message: string };

type ThemeMode = "light" | "dark";

const THEME_STORAGE_KEY = "qg-theme-mode";

function resolveInitialTheme(): ThemeMode {
  const attr = document.documentElement.dataset.mode;
  if (attr === "light" || attr === "dark") {
    return attr;
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

export default function App() {
  const [state, setState] = useState<ConnectionState>({ kind: "loading" });
  const [themeMode, setThemeMode] = useState<ThemeMode>(resolveInitialTheme);
  const activeRequestRef = useRef<AbortController | null>(null);

  const loadHealth = useCallback(async () => {
    activeRequestRef.current?.abort();
    const controller = new AbortController();
    activeRequestRef.current = controller;

    setState({ kind: "loading" });
    try {
      const data = await fetchHealth(controller.signal);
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
    void loadHealth();
    return () => activeRequestRef.current?.abort();
  }, [loadHealth]);

  const toggleTheme = () => {
    const next: ThemeMode = themeMode === "dark" ? "light" : "dark";
    document.documentElement.dataset.mode = next;
    localStorage.setItem(THEME_STORAGE_KEY, next);
    setThemeMode(next);
  };

  return (
    <main className="flex min-h-dvh items-center justify-center bg-paper p-6 text-ink">
      <section className="w-full max-w-lg rounded-card border border-rule bg-paper-2 p-8 shadow-card">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-outlier text-xs text-accent">
              LangGraph SQL Operator
            </p>
            <h1 className="mt-1 font-display text-2xl font-semibold text-ink">
              QueryGuard Studio
            </h1>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={toggleTheme}
              className="min-h-9 rounded-control border border-rule bg-paper px-3 text-sm font-medium text-ink-2 transition-colors hover:bg-paper-3 active:translate-y-px"
            >
              {themeMode === "dark" ? "Light mode" : "Dark mode"}
            </button>
            <button
              type="button"
              disabled={state.kind === "loading"}
              onClick={() => void loadHealth()}
              className="min-h-9 rounded-control border border-accent bg-accent px-3 text-sm font-medium text-accent-ink transition-opacity hover:opacity-90 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-55"
            >
              Refresh
            </button>
          </div>
        </div>

        <p className="mt-3 text-sm text-muted">
          Emerald Studio design system locked. Backend connectivity status:
        </p>

        <div className="mt-6 rounded-control border border-rule bg-paper p-4 text-sm text-ink">
          {state.kind === "loading" && (
            <p className="text-muted">Checking /api/health…</p>
          )}

          {state.kind === "error" && (
            <div className="space-y-1">
              <p className="font-semibold text-error">Backend Offline</p>
              <p className="text-muted">{state.message}</p>
            </div>
          )}

          {state.kind === "connected" && (
            <dl className="grid grid-cols-2 gap-y-2.5 text-ink-2">
              <dt className="text-muted">Status</dt>
              <dd className="font-semibold text-accent">
                Connected ({state.data.status})
              </dd>

              <dt className="text-muted">Environment</dt>
              <dd>{state.data.environment}</dd>

              <dt className="text-muted">Gemini Model</dt>
              <dd className="font-outlier text-xs">{state.data.llm_model}</dd>

              <dt className="text-muted">Gemini API Key</dt>
              <dd>
                {state.data.llm_configured ? "Configured" : "Not configured"}
              </dd>

              <dt className="text-muted">LangSmith Tracing</dt>
              <dd>{state.data.langsmith_enabled ? "Enabled" : "Disabled"}</dd>
            </dl>
          )}
        </div>
      </section>
    </main>
  );
}
