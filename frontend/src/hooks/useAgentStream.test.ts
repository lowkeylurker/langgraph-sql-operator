import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { createMockAgentTransport } from "../lib/mockAgentTransport";
import { FatalSseError } from "../lib/sseClient";
import { createNewThread } from "../lib/storage";
import type { AgentTransport } from "../lib/transport";
import type { ThreadSession } from "../lib/types";
import { useAgentStream } from "./useAgentStream";

function makeUpdater(initial: ThreadSession) {
  let current = initial;
  const updateThread = (threadId: string, updater: (prev: ThreadSession) => ThreadSession) => {
    if (current.threadId === threadId) {
      current = updater(current);
    }
  };
  return { getCurrent: () => current, updateThread };
}

describe("useAgentStream", () => {
  it("streams read query steps, sqlMeta, result, and answer into thread", async () => {
    const initial = createNewThread();
    const { getCurrent, updateThread } = makeUpdater(initial);
    const transport = createMockAgentTransport({ stepDelayMs: 0 });

    const { result } = renderHook(() =>
      useAgentStream({
        activeThread: initial,
        transport,
        updateThread,
      }),
    );

    await act(async () => {
      await result.current.sendPrompt("Calculate total revenue grouped by order status.");
    });

    expect(result.current.runState.kind).toBe("idle");
    const updated = getCurrent();
    expect(updated.messages).toHaveLength(2);
    expect(updated.activeResult?.columns).toContain("ord_st_cd");
    expect(updated.traceSteps.length).toBeGreaterThanOrEqual(2);
  });

  it("pauses on hitl_interrupt and resumes on approve", async () => {
    const initial = createNewThread();
    const { getCurrent, updateThread } = makeUpdater(initial);
    const transport = createMockAgentTransport({ stepDelayMs: 0 });

    const { result, rerender } = renderHook(
      ({ thread }: { thread: ThreadSession }) =>
        useAgentStream({
          activeThread: thread,
          transport,
          updateThread,
        }),
      { initialProps: { thread: initial } },
    );

    await act(async () => {
      await result.current.sendPrompt(
        "Customer Nguyen Van A requested to cancel order #102. Update its status to CANCELLED.",
      );
    });

    expect(result.current.runState.kind).toBe("awaiting_approval");
    const interrupted = getCurrent();
    expect(interrupted.pendingInterrupt).not.toBeNull();

    rerender({ thread: interrupted });

    if (interrupted.pendingInterrupt) {
      await act(async () => {
        await result.current.resolveInterrupt(interrupted.pendingInterrupt!.interruptId, {
          action: "approve",
        });
      });
    }

    expect(result.current.runState.kind).toBe("idle");
    const finalized = getCurrent();
    expect(finalized.pendingInterrupt).toBeNull();
    expect(finalized.messages[finalized.messages.length - 1]?.hitlOutcome).toBe("approved");
  });

  it("preserves pendingInterrupt and ApprovalCard when edit_approve fails with HTTP 400", async () => {
    const interrupt = {
      interruptId: "call_write_1",
      toolName: "execute_write_sql" as const,
      sql: "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102",
      summary: "Cancel order #102",
    };
    const initial: ThreadSession = {
      ...createNewThread(),
      pendingInterrupt: interrupt,
      messages: [
        {
          id: "ast_1",
          role: "assistant",
          content: "",
          createdAt: 1000,
          interrupt,
        },
      ],
    };
    const { getCurrent, updateThread } = makeUpdater(initial);
    const rejectingTransport: AgentTransport = {
      mode: "live",
      streamTurn: vi.fn(),
      resumeInterrupt: vi
        .fn()
        .mockRejectedValue(
          new FatalSseError("Invalid write SQL: Forbidden keyword 'DROP'", 400),
        ),
      getSchemaCatalog: vi.fn().mockResolvedValue([]),
    };

    const { result } = renderHook(() =>
      useAgentStream({
        activeThread: initial,
        transport: rejectingTransport,
        updateThread,
      }),
    );

    await act(async () => {
      await result.current.resolveInterrupt(interrupt.interruptId, {
        action: "edit_approve",
        editedSql: "DROP TABLE orders",
      });
    });

    expect(result.current.runState.kind).toBe("awaiting_approval");
    const afterFailure = getCurrent();
    expect(afterFailure.pendingInterrupt).toEqual(interrupt);
    expect(afterFailure.messages).toHaveLength(1);
    expect(afterFailure.messages[0].hitlOutcome).toBeUndefined();
    expect(afterFailure.messages[0].errorMessage).toMatch(/Forbidden keyword 'DROP'/i);
  });

  it("updates existing thinking_step in place when backend reuses the same step id", async () => {
    const initial = createNewThread();
    const { getCurrent, updateThread } = makeUpdater(initial);
    const transport: AgentTransport = {
      mode: "live",
      streamTurn: vi.fn(async ({ onEvent }) => {
        onEvent({
          type: "thinking_step",
          step: {
            id: "intent_router_abc123",
            node: "intent_router",
            label: "Analyzing request intent",
            status: "running",
            timestamp: 1000,
          },
        });
        onEvent({
          type: "thinking_step",
          step: {
            id: "intent_router_abc123",
            node: "intent_router",
            label: "Classified intent as database_task",
            status: "done",
            timestamp: 1200,
          },
        });
        onEvent({
          type: "thinking_step",
          step: {
            id: "list_tables_def456",
            node: "list_tables",
            label: "Listed database tables",
            status: "done",
            timestamp: 1400,
          },
        });
        onEvent({ type: "done" });
      }),
      resumeInterrupt: vi.fn(),
      getSchemaCatalog: vi.fn().mockResolvedValue([]),
    };

    const { result } = renderHook(() =>
      useAgentStream({
        activeThread: initial,
        transport,
        updateThread,
      }),
    );

    await act(async () => {
      await result.current.sendPrompt("List tables");
    });

    const updated = getCurrent();
    expect(updated.traceSteps).toHaveLength(2);
    expect(updated.traceSteps[0]).toMatchObject({
      id: "intent_router_abc123",
      status: "done",
      label: "Classified intent as database_task",
    });
    expect(updated.traceSteps[1].id).toBe("list_tables_def456");

    const assistantMsg = updated.messages[1];
    expect(assistantMsg.steps).toHaveLength(2);
    expect(assistantMsg.steps?.[0].status).toBe("done");
  });

  it("clears hitlOutcome when edit_approve triggers a follow-up HITL interrupt", async () => {
    const firstInterrupt = {
      interruptId: "call_write_1",
      toolName: "execute_write_sql" as const,
      sql: "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;",
      summary: "Review and approve this database write operation before execution.",
    };
    const reInterrupt = {
      interruptId: "call_write_1",
      toolName: "execute_write_sql" as const,
      sql: "UPDATE orders SET ord_st_cd = 'CANCELLED';",
      summary: "Edited SQL omits WHERE clause and updates every order.",
    };
    const initial: ThreadSession = {
      ...createNewThread(),
      pendingInterrupt: firstInterrupt,
      messages: [
        {
          id: "ast_1",
          role: "assistant",
          content: "",
          createdAt: 1000,
          interrupt: firstInterrupt,
        },
      ],
    };
    const { getCurrent, updateThread } = makeUpdater(initial);
    const transport: AgentTransport = {
      mode: "live",
      streamTurn: vi.fn(),
      resumeInterrupt: vi.fn(async ({ onEvent }) => {
        onEvent({
          type: "thinking_step",
          step: {
            id: "review_1",
            node: "review_edited_write",
            label: "Edited SQL requires re-confirmation",
            status: "warn",
            detail: reInterrupt.summary,
            timestamp: 1100,
          },
        });
        onEvent({ type: "hitl_interrupt", interrupt: reInterrupt });
      }),
      getSchemaCatalog: vi.fn().mockResolvedValue([]),
    };

    const { result } = renderHook(() =>
      useAgentStream({
        activeThread: initial,
        transport,
        updateThread,
      }),
    );

    await act(async () => {
      await result.current.resolveInterrupt(firstInterrupt.interruptId, {
        action: "edit_approve",
        editedSql: reInterrupt.sql,
      });
    });

    expect(result.current.runState.kind).toBe("awaiting_approval");
    const updated = getCurrent();
    expect(updated.messages).toHaveLength(2);
    expect(updated.messages[0].hitlOutcome).toBe("edited");
    expect(updated.messages[1].interrupt).toEqual(reInterrupt);
    expect(updated.messages[1].hitlOutcome).toBeUndefined();
  });
});
