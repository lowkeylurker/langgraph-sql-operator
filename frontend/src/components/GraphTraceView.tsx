import { AlertTriangle, CheckCircle2, GitBranch, Loader2, XCircle } from "lucide-react";
import type { ThinkingStep } from "../lib/types";

interface GraphTraceViewProps {
  steps: ThinkingStep[];
}

export function GraphTraceView({ steps }: GraphTraceViewProps) {
  if (steps.length === 0) {
    return (
      <div className="flex h-full min-h-60 flex-col items-center justify-center rounded-card border border-dashed border-rule bg-paper-2 p-6 text-center">
        <GitBranch className="h-6 w-6 text-muted" aria-hidden="true" />
        <p className="mt-2 font-medium text-ink-2">No graph trace recorded</p>
        <p className="mt-1 max-w-sm text-sm text-muted">
          LangGraph node transitions, reflection retries, and approval checkpoints appear here in real
          time.
        </p>
      </div>
    );
  }

  return (
    <ol className="space-y-2.5">
      {steps.map((step, index) => {
        const time = new Date(step.timestamp).toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        });

        return (
          <li
            key={step.id}
            className="rounded-card border border-rule bg-paper p-3.5 shadow-card"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                {step.status === "running" && (
                  <Loader2 className="h-4 w-4 animate-spin text-accent" aria-hidden="true" />
                )}
                {step.status === "done" && (
                  <CheckCircle2 className="h-4 w-4 text-accent" aria-hidden="true" />
                )}
                {step.status === "warn" && (
                  <AlertTriangle className="h-4 w-4 text-warn" aria-hidden="true" />
                )}
                {step.status === "error" && (
                  <XCircle className="h-4 w-4 text-error" aria-hidden="true" />
                )}
                <span className="font-outlier text-xs font-medium text-ink">
                  #{index + 1} · {step.node}
                </span>
              </div>
              <span className="font-outlier text-xs text-muted">{time}</span>
            </div>

            <p className="mt-1.5 text-sm text-ink-2">{step.label}</p>

            {step.errorMessage && (
              <p className="mt-2 rounded-control border border-warn bg-warn-soft px-2.5 py-1.5 font-outlier text-xs text-warn">
                {step.errorMessage}
              </p>
            )}

            {step.sql && (
              <pre className="mt-2 overflow-x-auto rounded-control bg-code p-2.5 font-outlier text-xs text-code-text">
                <code>{step.sql}</code>
              </pre>
            )}
          </li>
        );
      })}
    </ol>
  );
}
