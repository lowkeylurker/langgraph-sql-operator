import { useCallback, useEffect, useRef, useState } from "react";
import { FatalSseError } from "../lib/sseClient";
import type { AgentTransport } from "../lib/transport";
import type {
  AgentRunState,
  AgentStreamEvent,
  ChatMessage,
  HitlDecision,
  ThinkingStep,
  ThreadSession,
} from "../lib/types";

interface UseAgentStreamOptions {
  activeThread: ThreadSession;
  transport: AgentTransport;
  updateThread: (threadId: string, updater: (prev: ThreadSession) => ThreadSession) => void;
  onResultReceived?: () => void;
  onSqlGenerated?: () => void;
}

function makeMessageId(prefix: string): string {
  return `${prefix}_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
}

function deriveThreadTitle(prompt: string): string {
  const clean = prompt.trim().replace(/\s+/g, " ");
  if (clean.length <= 42) {
    return clean;
  }
  return `${clean.slice(0, 41)}…`;
}

function outcomeFromDecision(decision: HitlDecision): "approved" | "rejected" | "edited" {
  if (decision.action === "reject") return "rejected";
  if (decision.action === "edit_approve") return "edited";
  return "approved";
}

function upsertThinkingStep(steps: ThinkingStep[], nextStep: ThinkingStep): ThinkingStep[] {
  const existingIdx = steps.findIndex((step) => step.id === nextStep.id);
  if (existingIdx === -1) {
    return [...steps, nextStep];
  }
  return steps.map((step, idx) => (idx === existingIdx ? nextStep : step));
}

export function useAgentStream({
  activeThread,
  transport,
  updateThread,
  onResultReceived,
  onSqlGenerated,
}: UseAgentStreamOptions) {
  const [runState, setRunState] = useState<AgentRunState>(() =>
    activeThread.pendingInterrupt
      ? { kind: "awaiting_approval", interrupt: activeThread.pendingInterrupt }
      : { kind: "idle" },
  );

  const abortRef = useRef<AbortController | null>(null);
  const currentThreadId = activeThread.threadId;

  useEffect(() => {
    setRunState(
      activeThread.pendingInterrupt
        ? { kind: "awaiting_approval", interrupt: activeThread.pendingInterrupt }
        : { kind: "idle" },
    );
  }, [activeThread.threadId, activeThread.pendingInterrupt]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, [currentThreadId]);

  const cancelStream = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setRunState(
      activeThread.pendingInterrupt
        ? { kind: "awaiting_approval", interrupt: activeThread.pendingInterrupt }
        : { kind: "idle" },
    );
  }, [activeThread.pendingInterrupt]);

  const applyStreamEvent = useCallback(
    (
      threadId: string,
      assistantMsgId: string,
      event: AgentStreamEvent,
    ): "interrupt" | "error" | "continue" => {
      switch (event.type) {
        case "thinking_step":
          updateThread(threadId, (prev) => ({
            ...prev,
            updatedAt: Date.now(),
            traceSteps: upsertThinkingStep(prev.traceSteps, event.step),
            messages: prev.messages.map((msg) =>
              msg.id === assistantMsgId
                ? { ...msg, steps: upsertThinkingStep(msg.steps ?? [], event.step) }
                : msg,
            ),
          }));
          return "continue";

        case "sql_generated":
          onSqlGenerated?.();
          updateThread(threadId, (prev) => ({
            ...prev,
            updatedAt: Date.now(),
            activeSql: event.sqlMeta,
            messages: prev.messages.map((msg) =>
              msg.id === assistantMsgId ? { ...msg, sqlMeta: event.sqlMeta } : msg,
            ),
          }));
          return "continue";

        case "sql_result":
          onResultReceived?.();
          updateThread(threadId, (prev) => ({
            ...prev,
            updatedAt: Date.now(),
            activeResult: event.result,
            messages: prev.messages.map((msg) =>
              msg.id === assistantMsgId ? { ...msg, result: event.result } : msg,
            ),
          }));
          return "continue";

        case "hitl_interrupt":
          updateThread(threadId, (prev) => ({
            ...prev,
            updatedAt: Date.now(),
            pendingInterrupt: event.interrupt,
            messages: prev.messages.map((msg) =>
              msg.id === assistantMsgId
                ? { ...msg, interrupt: event.interrupt, hitlOutcome: undefined }
                : msg,
            ),
          }));
          setRunState({ kind: "awaiting_approval", interrupt: event.interrupt });
          return "interrupt";

        case "answer_delta":
          updateThread(threadId, (prev) => ({
            ...prev,
            updatedAt: Date.now(),
            messages: prev.messages.map((msg) =>
              msg.id === assistantMsgId
                ? { ...msg, content: `${msg.content}${event.delta}` }
                : msg,
            ),
          }));
          return "continue";

        case "error":
          updateThread(threadId, (prev) => ({
            ...prev,
            updatedAt: Date.now(),
            messages: prev.messages.map((msg) =>
              msg.id === assistantMsgId ? { ...msg, errorMessage: event.message } : msg,
            ),
          }));
          setRunState({ kind: "error", message: event.message });
          return "error";

        case "done":
          return "continue";
      }
    },
    [onResultReceived, onSqlGenerated, updateThread],
  );

  const sendPrompt = useCallback(
    async (rawPrompt: string) => {
      const prompt = rawPrompt.trim();
      if (!prompt || runState.kind === "streaming" || runState.kind === "awaiting_approval") {
        return;
      }

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      const now = Date.now();
      const userMsg: ChatMessage = {
        id: makeMessageId("usr"),
        role: "user",
        content: prompt,
        createdAt: now,
      };
      const assistantMsgId = makeMessageId("ast");
      const assistantMsg: ChatMessage = {
        id: assistantMsgId,
        role: "assistant",
        content: "",
        createdAt: now + 1,
        steps: [],
      };

      updateThread(currentThreadId, (prev) => ({
        ...prev,
        title: prev.messages.length === 0 ? deriveThreadTitle(prompt) : prev.title,
        updatedAt: now,
        traceSteps: [],
        messages: [...prev.messages, userMsg, assistantMsg],
      }));

      setRunState({ kind: "streaming", startedAt: now });
      let pausedForApproval = false;
      let errored = false;

      try {
        await transport.streamTurn({
          threadId: currentThreadId,
          prompt,
          signal: controller.signal,
          onEvent: (event) => {
            const outcome = applyStreamEvent(currentThreadId, assistantMsgId, event);
            if (outcome === "interrupt") pausedForApproval = true;
            if (outcome === "error") errored = true;
          },
        });

        if (!pausedForApproval && !errored && !controller.signal.aborted) {
          setRunState({ kind: "idle" });
        }
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        const message = error instanceof Error ? error.message : "Failed to stream response";
        updateThread(currentThreadId, (prev) => ({
          ...prev,
          messages: prev.messages.map((msg) =>
            msg.id === assistantMsgId ? { ...msg, errorMessage: message } : msg,
          ),
        }));
        setRunState({ kind: "error", message });
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null;
        }
      }
    },
    [applyStreamEvent, currentThreadId, runState.kind, transport, updateThread],
  );

  const resolveInterrupt = useCallback(
    async (interruptId: string, decision: HitlDecision) => {
      if (runState.kind === "streaming") {
        return;
      }

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      const previousInterrupt =
        activeThread.pendingInterrupt?.interruptId === interruptId
          ? activeThread.pendingInterrupt
          : null;
      const assistantMsgId = makeMessageId("ast_res");
      const resumeMsg: ChatMessage = {
        id: assistantMsgId,
        role: "assistant",
        content: "",
        createdAt: Date.now(),
        steps: [],
        hitlOutcome: outcomeFromDecision(decision),
      };

      // Clear any previous inline validation error on the approval message before retrying.
      updateThread(currentThreadId, (prev) => ({
        ...prev,
        messages: prev.messages.map((msg) =>
          msg.interrupt?.interruptId === interruptId ? { ...msg, errorMessage: undefined } : msg,
        ),
      }));

      setRunState({ kind: "streaming", startedAt: Date.now() });

      let committed = false;
      let pausedForApproval = false;
      let errored = false;

      const commitResumeStart = () => {
        if (committed) {
          return;
        }
        committed = true;
        updateThread(currentThreadId, (prev) => ({
          ...prev,
          pendingInterrupt: null,
          updatedAt: Date.now(),
          messages: [
            ...prev.messages.map((msg) =>
              msg.interrupt?.interruptId === interruptId
                ? { ...msg, hitlOutcome: outcomeFromDecision(decision), errorMessage: undefined }
                : msg,
            ),
            resumeMsg,
          ],
        }));
      };

      try {
        await transport.resumeInterrupt({
          threadId: currentThreadId,
          interruptId,
          decision,
          signal: controller.signal,
          onEvent: (event) => {
            commitResumeStart();
            const outcome = applyStreamEvent(currentThreadId, assistantMsgId, event);
            if (outcome === "interrupt") pausedForApproval = true;
            if (outcome === "error") errored = true;
          },
        });

        commitResumeStart();
        if (!pausedForApproval && !errored && !controller.signal.aborted) {
          setRunState({ kind: "idle" });
        }
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        const message = error instanceof Error ? error.message : "Failed to resume execution";
        const isStaleInterruptConflict =
          error instanceof FatalSseError &&
          error.status === 409 &&
          /no active interrupt/i.test(error.message);

        if (!committed && previousInterrupt && !isStaleInterruptConflict) {
          updateThread(currentThreadId, (prev) => ({
            ...prev,
            pendingInterrupt: previousInterrupt,
            messages: prev.messages.map((msg) =>
              msg.interrupt?.interruptId === interruptId ? { ...msg, errorMessage: message } : msg,
            ),
          }));
          setRunState({ kind: "awaiting_approval", interrupt: previousInterrupt });
        } else if (!committed) {
          updateThread(currentThreadId, (prev) => ({
            ...prev,
            pendingInterrupt: null,
            messages: prev.messages.map((msg) =>
              msg.interrupt?.interruptId === interruptId ? { ...msg, errorMessage: message } : msg,
            ),
          }));
          setRunState({ kind: "error", message });
        } else {
          updateThread(currentThreadId, (prev) => ({
            ...prev,
            messages: prev.messages.map((msg) =>
              msg.id === assistantMsgId ? { ...msg, errorMessage: message } : msg,
            ),
          }));
          setRunState({ kind: "error", message });
        }
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null;
        }
      }
    },
    [
      activeThread.pendingInterrupt,
      applyStreamEvent,
      currentThreadId,
      runState.kind,
      transport,
      updateThread,
    ],
  );

  return {
    runState,
    sendPrompt,
    resolveInterrupt,
    cancelStream,
  };
}
