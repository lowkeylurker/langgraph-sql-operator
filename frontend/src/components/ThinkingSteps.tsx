import { AlertTriangle, CheckCircle2, ChevronRight, Loader2, XCircle } from "lucide-react";
import type { ThinkingStep } from "../lib/types";

interface ThinkingStepsProps {
  steps: ThinkingStep[];
  isStreaming: boolean;
}

function StepIcon({ status }: { status: ThinkingStep["status"] }) {
  switch (status) {
    case "running":
      return <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-accent" aria-hidden="true" />;
    case "done":
      return <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />;
    case "warn":
      return <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-warn" aria-hidden="true" />;
    case "error":
      return <XCircle className="h-3.5 w-3.5 shrink-0 text-error" aria-hidden="true" />;
  }
}

export function ThinkingSteps({ steps, isStreaming }: ThinkingStepsProps) {
  if (steps.length === 0) {
    return null;
  }

  const hasRetryOrWarn = steps.some((step) => step.status === "warn" || step.status === "error");

  return (
    <details
      open={isStreaming || hasRetryOrWarn}
      className="group rounded-control border border-rule bg-paper px-3 py-2 text-xs"
    >
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 font-medium text-ink-2 select-none">
        <span className="inline-flex items-center gap-1.5">
          <ChevronRight
            className="h-3.5 w-3.5 text-muted transition-transform group-open:rotate-90"
            aria-hidden="true"
          />
          <span>
            Reasoning Trace ({steps.length} {steps.length === 1 ? "step" : "steps"})
          </span>
        </span>
        {isStreaming && (
          <span className="font-outlier text-accent">Streaming…</span>
        )}
      </summary>

      <ol className="mt-2.5 space-y-2 border-t border-rule pt-2.5">
        {steps.map((step) => (
          <li key={step.id} className="space-y-1">
            <div className="flex items-start gap-2">
              <div className="mt-0.5">
                <StepIcon status={step.status} />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="rounded-control bg-paper-2 px-1.5 py-0.5 font-outlier text-[11px] text-muted">
                    {step.node}
                  </span>
                  <span className="text-ink-2">{step.label}</span>
                </div>
                {step.detail && <p className="mt-0.5 text-muted">{step.detail}</p>}
                {step.errorMessage && (
                  <p className="mt-1 rounded-control bg-warn-soft px-2 py-1 font-outlier text-[11px] text-warn">
                    {step.errorMessage}
                  </p>
                )}
              </div>
            </div>
          </li>
        ))}
      </ol>
    </details>
  );
}
