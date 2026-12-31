import { Check, Table2 } from "lucide-react";
import type { Components } from "react-markdown";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ChatMessage, HitlDecision } from "../lib/types";
import { ApprovalCard } from "./ApprovalCard";
import { ThinkingSteps } from "./ThinkingSteps";

const markdownComponents: Components = {
  h1: ({ children }) => (
    <h1 className="mt-3 font-display text-lg font-semibold text-ink first:mt-0">{children}</h1>
  ),
  h2: ({ children }) => (
    <h2 className="mt-3 font-display text-base font-semibold text-ink first:mt-0">{children}</h2>
  ),
  h3: ({ children }) => (
    <h3 className="mt-2.5 font-display text-sm font-semibold text-ink first:mt-0">{children}</h3>
  ),
  h4: ({ children }) => (
    <h4 className="mt-2 font-display text-sm font-medium text-ink first:mt-0">{children}</h4>
  ),
  p: ({ children }) => <p className="leading-relaxed">{children}</p>,
  blockquote: ({ children }) => (
    <blockquote className="my-2 rounded-r-control border-l-2 border-accent bg-paper px-3 py-1.5 text-muted italic">
      {children}
    </blockquote>
  ),
  a: ({ href, children }) => (
    <a
      href={href}
      target="_blank"
      rel="noreferrer noopener"
      className="text-accent underline underline-offset-2 transition-colors hover:text-ink"
    >
      {children}
    </a>
  ),
  hr: () => <hr className="my-3 border-rule" />,
  del: ({ children }) => <del className="text-muted line-through">{children}</del>,
  table: ({ children }) => (
    <div className="my-2 overflow-x-auto rounded-control border border-rule bg-paper">
      <table className="w-full border-collapse text-left text-xs">{children}</table>
    </div>
  ),
  thead: ({ children }) => <thead className="border-b border-rule bg-paper-2">{children}</thead>,
  tbody: ({ children }) => <tbody className="divide-y divide-rule">{children}</tbody>,
  tr: ({ children }) => <tr className="transition-colors hover:bg-paper-2">{children}</tr>,
  th: ({ children }) => (
    <th className="whitespace-nowrap px-3 py-2 font-outlier text-[11px] font-medium text-ink-2">
      {children}
    </th>
  ),
  td: ({ children }) => <td className="px-3 py-2 align-top text-ink">{children}</td>,
  input: ({ type, checked }) => {
    if (type === "checkbox") {
      const isChecked = Boolean(checked);
      return (
        <span
          role="checkbox"
          aria-checked={isChecked}
          aria-disabled="true"
          className={`mr-1.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-control border align-text-bottom ${
            isChecked
              ? "border-accent bg-accent text-accent-ink"
              : "border-rule bg-paper text-transparent"
          }`}
        >
          {isChecked && <Check className="h-3 w-3 stroke-[2.5]" aria-hidden="true" />}
        </span>
      );
    }
    return null;
  },
};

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
          <Markdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
            {message.content}
          </Markdown>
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
