import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { createMockAgentTransport } from "../lib/mockAgentTransport";
import { createNewThread } from "../lib/storage";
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
});
