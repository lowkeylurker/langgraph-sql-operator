import { useState } from "react";
import { Check, Code2, Copy } from "lucide-react";
import type { SqlStatementMeta } from "../lib/types";

interface SqlCodeViewProps {
  sqlMeta: SqlStatementMeta | null;
}

export function SqlCodeView({ sqlMeta }: SqlCodeViewProps) {
  const [copied, setCopied] = useState(false);

  if (!sqlMeta) {
    return (
      <div className="flex h-full min-h-60 flex-col items-center justify-center rounded-card border border-dashed border-rule bg-paper-2 p-6 text-center">
        <Code2 className="h-6 w-6 text-muted" aria-hidden="true" />
        <p className="mt-2 font-medium text-ink-2">No SQL statement generated yet</p>
        <p className="mt-1 max-w-sm text-sm text-muted">
          The active SQL query, attempt counter, and read/write classification will appear here.
        </p>
      </div>
    );
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(sqlMeta.sql);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard unavailable
    }
  };

  return (
    <div className="rounded-card border border-rule bg-paper shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule bg-paper-2 px-3.5 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`rounded-pill border px-2 py-0.5 font-outlier text-xs font-medium ${
              sqlMeta.kind === "write"
                ? "border-warn bg-warn-soft text-warn"
                : "border-rule bg-accent-soft text-accent"
            }`}
          >
            {sqlMeta.kind === "write" ? "Write · Approval" : "Read-only"}
          </span>
          <span className="font-outlier text-xs text-muted">
            Attempt {sqlMeta.attempt}/{sqlMeta.maxAttempts}
          </span>
          <span className="rounded-control bg-paper px-2 py-0.5 font-outlier text-xs text-ink-2">
            {sqlMeta.status}
          </span>
        </div>

        <button
          type="button"
          onClick={() => void handleCopy()}
          className="inline-flex min-h-8 items-center gap-1.5 rounded-control border border-rule bg-paper px-2.5 text-xs font-medium text-ink-2 transition-colors hover:bg-paper-3"
        >
          {copied ? (
            <Check className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
          ) : (
            <Copy className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          <span>{copied ? "Copied" : "Copy SQL"}</span>
        </button>
      </div>

      <pre className="overflow-x-auto bg-code p-4 font-outlier text-xs leading-relaxed text-code-text">
        <code>{sqlMeta.sql}</code>
      </pre>
    </div>
  );
}
