import { AlertTriangle, CheckCircle2, Loader2, XCircle } from "lucide-react";
import type { ThinkingStep } from "../lib/types";
import { Disclosure } from "./ui/Disclosure";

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
    <Disclosure
      defaultOpen={isStreaming || hasRetryOrWarn}
      className="rounded-control border border-rule bg-paper px-3 py-2 text-xs"
      buttonClassName="font-medium text-ink-2 hover:text-ink"
      summary={
        <span>
          Reasoning Trace ({steps.length} {steps.length === 1 ? "step" : "steps"})
        </span>
      }
      trailing={isStreaming ? <span className="font-outlier text-accent">Streaming…</span> : null}
    >
      <ol className="mt-2.5 space-y-2 border-t border-rule pt-2.5">
        {steps.map((step) => (
          <li key={step.id} className="thinking-step-enter space-y-1">
            <div className="flex items-start gap-2">
              <div key={step.status} className="thinking-icon-enter mt-0.5">
                <StepIcon status={step.status} />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="rounded-control bg-paper-2 px-1.5 py-0.5 font-outlier text-[11px] text-muted">
                    {step.node}
                  </span>
                  <span
                    key={`${step.status}-${step.label}`}
                    className={
                      step.status === "running"
                        ? "thinking-label-enter thinking-shimmer font-medium"
                        : "thinking-label-enter text-ink-2"
                    }
                  >
                    {step.label}
                  </span>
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
    </Disclosure>
  );
}
