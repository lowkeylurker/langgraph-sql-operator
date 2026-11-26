import { useState } from "react";
import { Pencil, ShieldAlert } from "lucide-react";
import type { HitlDecision, HitlInterrupt } from "../lib/types";

interface ApprovalCardProps {
  interrupt: HitlInterrupt;
  disabled: boolean;
  outcome?: "approved" | "rejected" | "edited";
  onDecision: (decision: HitlDecision) => void;
}

export function ApprovalCard({
  interrupt,
  disabled,
  outcome,
  onDecision,
}: ApprovalCardProps) {
  const [isEditing, setIsEditing] = useState(false);
  const [editedSql, setEditedSql] = useState(interrupt.sql);

  const isResolved = outcome !== undefined;
  const trimmedEditedSql = editedSql.trim();

  return (
    <section
      aria-label="Human-in-the-loop SQL approval"
      className="rounded-card border border-warn bg-warn-soft p-3.5 text-sm shadow-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex items-center gap-2 font-medium text-warn">
          <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>HITL Approval Gate</span>
        </div>
        <span className="rounded-pill border border-rule bg-paper px-2 py-0.5 font-outlier text-xs text-ink-2">
          {interrupt.toolName}
        </span>
      </div>

      <p className="mt-2 text-ink">{interrupt.summary}</p>

      {!isEditing ? (
        <pre className="mt-2.5 overflow-x-auto rounded-control border border-rule bg-code p-3 font-outlier text-xs leading-relaxed text-code-text">
          <code>{interrupt.sql}</code>
        </pre>
      ) : (
        <div className="mt-2.5 space-y-1.5">
          <label
            htmlFor={`edit-sql-${interrupt.interruptId}`}
            className="block text-xs font-medium text-ink-2"
          >
            Edit SQL before execution
          </label>
          <textarea
            id={`edit-sql-${interrupt.interruptId}`}
            aria-label="Edit SQL statement"
            rows={4}
            value={editedSql}
            onChange={(event) => setEditedSql(event.target.value)}
            className="w-full rounded-control border border-rule bg-code p-2.5 font-outlier text-xs leading-relaxed text-code-text"
          />
        </div>
      )}

      {isResolved ? (
        <p className="mt-3 font-outlier text-xs font-medium text-ink-2">
          Decision recorded: <span className="font-semibold text-ink">{outcome}</span>
        </p>
      ) : (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {!isEditing ? (
            <>
              <button
                type="button"
                disabled={disabled}
                onClick={() => onDecision({ action: "approve" })}
                className="min-h-9 rounded-control bg-accent px-3.5 text-sm font-medium text-accent-ink transition-opacity hover:opacity-90 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-55"
              >
                Approve
              </button>
              <button
                type="button"
                disabled={disabled}
                onClick={() => setIsEditing(true)}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-control border border-rule bg-paper px-3 text-sm font-medium text-ink-2 transition-colors hover:bg-paper-3 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-55"
              >
                <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Edit &amp; Approve</span>
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                disabled={disabled || trimmedEditedSql.length === 0}
                onClick={() =>
                  onDecision({ action: "edit_approve", editedSql: trimmedEditedSql })
                }
                className="min-h-9 rounded-control bg-accent px-3.5 text-sm font-medium text-accent-ink transition-opacity hover:opacity-90 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-55"
              >
                Run Edited SQL
              </button>
              <button
                type="button"
                disabled={disabled}
                onClick={() => {
                  setEditedSql(interrupt.sql);
                  setIsEditing(false);
                }}
                className="min-h-9 rounded-control border border-rule bg-paper px-3 text-sm font-medium text-ink-2 transition-colors hover:bg-paper-3"
              >
                Cancel Edit
              </button>
            </>
          )}

          <button
            type="button"
            disabled={disabled}
            onClick={() => onDecision({ action: "reject" })}
            className="ml-auto min-h-9 rounded-control border border-error bg-transparent px-3.5 text-sm font-medium text-error transition-colors hover:bg-error-soft active:translate-y-px disabled:cursor-not-allowed disabled:opacity-55"
          >
            Reject
          </button>
        </div>
      )}
    </section>
  );
}
