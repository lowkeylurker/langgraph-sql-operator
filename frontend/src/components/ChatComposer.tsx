import { useState, type KeyboardEvent } from "react";
import { Send, Square } from "lucide-react";
import type { AgentRunState } from "../lib/types";

interface QuickPrompt {
  id: string;
  label: string;
  prompt: string;
}

const DEMO_PROMPTS: QuickPrompt[] = [
  {
    id: "tc01",
    label: "TC-01 · Top 3 HCMC VIP",
    prompt:
      "Show me the top 3 VIP customers by total spending in Ho Chi Minh City and list the products they purchased.",
  },
  {
    id: "tc02",
    label: "TC-02 · Revenue Self-Correction",
    prompt: "Calculate total revenue grouped by order status.",
  },
  {
    id: "tc03",
    label: "TC-03 · HITL Cancel #102",
    prompt:
      "Customer Nguyen Van A requested to cancel order #102. Update its status to CANCELLED.",
  },
  {
    id: "tc04",
    label: "TC-04 · HITL Delete Cust #5",
    prompt: "Delete all order records belonging to customer ID 5.",
  },
];

interface ChatComposerProps {
  runState: AgentRunState;
  showQuickPrompts: boolean;
  onSubmit: (prompt: string) => void;
  onCancel: () => void;
}

export function ChatComposer({
  runState,
  showQuickPrompts,
  onSubmit,
  onCancel,
}: ChatComposerProps) {
  const [draft, setDraft] = useState("");
  const isStreaming = runState.kind === "streaming";
  const isAwaitingApproval = runState.kind === "awaiting_approval";
  const canSend = draft.trim().length > 0 && !isStreaming && !isAwaitingApproval;

  const submitDraft = () => {
    const trimmed = draft.trim();
    if (!trimmed || isStreaming || isAwaitingApproval) {
      return;
    }
    setDraft("");
    onSubmit(trimmed);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submitDraft();
    }
  };

  return (
    <div className="space-y-2.5 border-t border-rule bg-paper-2 p-3.5">
      {showQuickPrompts && (
        <div className="flex flex-wrap gap-1.5" aria-label="Demo scenario prompts">
          {DEMO_PROMPTS.map((item) => (
            <button
              key={item.id}
              type="button"
              disabled={isStreaming || isAwaitingApproval}
              onClick={() => onSubmit(item.prompt)}
              className="rounded-pill border border-rule bg-paper px-2.5 py-1 text-xs text-ink-2 transition-colors hover:border-accent hover:text-accent disabled:cursor-not-allowed disabled:opacity-55"
            >
              {item.label}
            </button>
          ))}
        </div>
      )}

      {isAwaitingApproval && (
        <p className="rounded-control bg-warn-soft px-2.5 py-1.5 text-xs text-warn">
          Execution paused at HITL gate. Approve, edit, or reject the pending SQL above to continue.
        </p>
      )}

      <div className="flex items-end gap-2">
        <textarea
          rows={2}
          value={draft}
          disabled={isAwaitingApproval}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask about customers, revenue, or order updates… (Enter to send)"
          className="min-h-11 flex-1 resize-none rounded-control border border-rule bg-paper px-3 py-2 text-sm text-ink placeholder:text-muted disabled:cursor-not-allowed disabled:opacity-60"
        />

        {isStreaming ? (
          <button
            type="button"
            onClick={onCancel}
            aria-label="Stop"
            className="inline-flex min-h-11 items-center gap-1.5 rounded-control border border-error bg-error-soft px-3.5 text-sm font-medium text-error transition-opacity hover:opacity-90"
          >
            <Square className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Stop</span>
          </button>
        ) : (
          <button
            type="button"
            disabled={!canSend}
            onClick={submitDraft}
            aria-label="Send prompt"
            className="inline-flex min-h-11 items-center gap-1.5 rounded-control bg-accent px-4 text-sm font-medium text-accent-ink transition-opacity hover:opacity-90 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Send</span>
          </button>
        )}
      </div>
    </div>
  );
}
