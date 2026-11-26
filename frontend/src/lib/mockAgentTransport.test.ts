import { describe, expect, it } from "vitest";
import { createMockAgentTransport } from "./mockAgentTransport";
import type { AgentStreamEvent } from "./types";

describe("mockAgentTransport", () => {
  it("simulates TC-02 self-correction from failed status guess to ord_st_cd", async () => {
    const transport = createMockAgentTransport({ stepDelayMs: 0 });
    const events: AgentStreamEvent[] = [];

    await transport.streamTurn({
      threadId: "thr_demo",
      prompt: "Calculate total revenue grouped by order status.",
      signal: new AbortController().signal,
      onEvent: (event) => events.push(event),
    });

    const warnSteps = events.filter(
      (e) => e.type === "thinking_step" && e.step.status === "warn",
    );
    const results = events.filter((e) => e.type === "sql_result");
    expect(warnSteps.length).toBeGreaterThanOrEqual(1);
    expect(results).toHaveLength(1);
    if (results[0].type === "sql_result") {
      expect(results[0].result.columns).toContain("ord_st_cd");
    }
  });

  it("pauses at hitl_interrupt for TC-03 and handles reject", async () => {
    const transport = createMockAgentTransport({ stepDelayMs: 0 });
    const streamEvents: AgentStreamEvent[] = [];

    await transport.streamTurn({
      threadId: "thr_demo",
      prompt:
        "Customer Nguyen Van A requested to cancel order #102. Update its status to CANCELLED.",
      signal: new AbortController().signal,
      onEvent: (event) => streamEvents.push(event),
    });

    const interruptEvt = streamEvents.find((e) => e.type === "hitl_interrupt");
    expect(interruptEvt).toBeDefined();

    if (interruptEvt?.type === "hitl_interrupt") {
      const rejectEvents: AgentStreamEvent[] = [];
      await transport.resumeInterrupt({
        threadId: "thr_demo",
        interruptId: interruptEvt.interrupt.interruptId,
        decision: { action: "reject" },
        signal: new AbortController().signal,
        onEvent: (event) => rejectEvents.push(event),
      });
      const answer = rejectEvents
        .filter((e) => e.type === "answer_delta")
        .map((e) => (e.type === "answer_delta" ? e.delta : ""))
        .join("");
      expect(answer).toMatch(/aborted|untouched|cancelled/i);
    }
  });

  it("handles TC-01 multi-table join query and chitchat routing", async () => {
    const transport = createMockAgentTransport({ stepDelayMs: 0 });
    const tc01Events: AgentStreamEvent[] = [];

    await transport.streamTurn({
      threadId: "thr_demo",
      prompt:
        "Show me the top 3 VIP customers by total spending in Ho Chi Minh City and list the products they purchased.",
      signal: new AbortController().signal,
      onEvent: (event) => tc01Events.push(event),
    });

    const resultEvt = tc01Events.find((e) => e.type === "sql_result");
    expect(resultEvt).toBeDefined();
    if (resultEvt?.type === "sql_result") {
      expect(resultEvt.result.rows).toHaveLength(3);
      expect(resultEvt.result.columns).toContain("full_name");
    }

    const chitchatEvents: AgentStreamEvent[] = [];
    await transport.streamTurn({
      threadId: "thr_demo",
      prompt: "Hello! Who are you?",
      signal: new AbortController().signal,
      onEvent: (event) => chitchatEvents.push(event),
    });

    expect(chitchatEvents.some((e) => e.type === "sql_generated")).toBe(false);
    expect(chitchatEvents.some((e) => e.type === "answer_delta")).toBe(true);
  });
});
