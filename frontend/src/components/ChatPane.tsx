import { useEffect, useRef } from "react";
import { Sparkles } from "lucide-react";
import type { AgentRunState, ChatMessage, HitlDecision } from "../lib/types";
import { ChatComposer } from "./ChatComposer";
import { MessageBubble } from "./MessageBubble";

interface ChatPaneProps {
  messages: ChatMessage[];
  runState: AgentRunState;
  onSendPrompt: (prompt: string) => void;
  onCancelStream: () => void;
  onHitlDecision: (interruptId: string, decision: HitlDecision) => void;
  onInspectResult: (message: ChatMessage) => void;
}

export function ChatPane({
  messages,
  runState,
  onSendPrompt,
  onCancelStream,
  onHitlDecision,
  onInspectResult,
}: ChatPaneProps) {
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, runState.kind]);

  return (
    <section
      aria-label="Conversational SQL operator"
      className="flex min-h-0 flex-col border-b border-rule bg-paper lg:border-r lg:border-b-0"
    >
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {messages.length === 0 ? (
          <div className="rounded-card border border-rule bg-paper-2 p-5 shadow-card">
            <div className="inline-flex items-center gap-2 font-outlier text-xs text-accent">
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Ready for Text-to-SQL</span>
            </div>
            <h2 className="mt-2 font-display text-lg font-semibold text-ink">
              Ask in plain language, inspect every SQL step
            </h2>
            <p className="mt-1.5 text-sm text-muted">
              QueryGuard discovers schemas autonomously, self-corrects failed SQLite queries up to
              3 retries, and pauses before any write statement for your explicit approval.
            </p>
          </div>
        ) : (
          messages.map((message, index) => {
            const isLast = index === messages.length - 1;
            return (
              <MessageBubble
                key={message.id}
                message={message}
                isStreaming={isLast && runState.kind === "streaming"}
                isApprovalDisabled={runState.kind === "streaming"}
                onHitlDecision={onHitlDecision}
                onInspectResult={onInspectResult}
              />
            );
          })
        )}
        <div ref={bottomRef} />
      </div>

      <ChatComposer
        runState={runState}
        showQuickPrompts={messages.length === 0}
        onSubmit={onSendPrompt}
        onCancel={onCancelStream}
      />
    </section>
  );
}
