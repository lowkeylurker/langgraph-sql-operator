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
