import { Table2 } from "lucide-react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ChatMessage, HitlDecision } from "../lib/types";
import { ApprovalCard } from "./ApprovalCard";
import { ThinkingSteps } from "./ThinkingSteps";

interface MessageBubbleProps {
  message: ChatMessage;
  isStreaming: boolean;
  isApprovalDisabled: boolean;
  onHitlDecision: (interruptId: string, decision: HitlDecision) => void;
  onInspectResult?: (message: ChatMessage) => void;
}

export function MessageBubble({
  message,
  isStreaming,
  isApprovalDisabled,
  onHitlDecision,
  onInspectResult,
}: MessageBubbleProps) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[88%] rounded-card border border-rule bg-accent-soft px-3.5 py-2.5 text-sm text-ink">
          <p className="whitespace-pre-wrap">{message.content}</p>
        </div>
      </div>
    );
  }

  return (
    <article className="space-y-2.5 rounded-card border border-rule bg-paper-2 p-3.5 text-sm shadow-card">
      {message.steps && message.steps.length > 0 && (
        <ThinkingSteps steps={message.steps} isStreaming={isStreaming} />
      )}

      {message.content && (
        <div className="space-y-2 text-ink-2 [&_code]:rounded-control [&_code]:bg-paper-3 [&_code]:px-1 [&_code]:py-0.5 [&_code]:font-outlier [&_code]:text-xs [&_ol]:list-decimal [&_ol]:pl-5 [&_pre]:overflow-x-auto [&_pre]:rounded-control [&_pre]:bg-code [&_pre]:p-3 [&_pre]:text-code-text [&_pre_code]:bg-transparent [&_pre_code]:p-0 [&_strong]:font-semibold [&_strong]:text-ink [&_ul]:list-disc [&_ul]:pl-5">
          <Markdown remarkPlugins={[remarkGfm]}>{message.content}</Markdown>
        </div>
      )}

      {message.errorMessage && (
        <div className="rounded-control border border-error bg-error-soft px-3 py-2 text-xs text-error">
          {message.errorMessage}
        </div>
      )}

      {message.interrupt && (
        <ApprovalCard
          interrupt={message.interrupt}
          disabled={isApprovalDisabled}
          outcome={message.hitlOutcome}
          onDecision={(decision) => onHitlDecision(message.interrupt!.interruptId, decision)}
        />
      )}

      {message.result && onInspectResult && (
        <div className="flex items-center justify-between border-t border-rule pt-2">
          <span className="font-outlier text-xs text-muted">
            {message.result.rowCount} {message.result.rowCount === 1 ? "row" : "rows"} returned
          </span>
          <button
            type="button"
            onClick={() => onInspectResult(message)}
            className="inline-flex min-h-8 items-center gap-1.5 rounded-control border border-rule bg-paper px-2.5 text-xs font-medium text-accent transition-colors hover:bg-paper-3"
          >
            <Table2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Open in Data Grid</span>
          </button>
        </div>
      )}
    </article>
  );
}
