import { describe, expect, it } from "vitest";
import { parseAgentStreamEvent, parseHealthStatus, parseThreadSnapshot } from "./types";

describe("parseHealthStatus", () => {
  it("parses valid backend health response", () => {
    const parsed = parseHealthStatus({
      status: "ok",
      service: "queryguard-backend",
      environment: "development",
      llm_model: "gemini-2.5-flash",
      llm_configured: false,
      langsmith_enabled: false,
    });
    expect(parsed.status).toBe("ok");
    expect(parsed.llm_model).toBe("gemini-2.5-flash");
  });

  it("throws descriptive error for malformed health response", () => {
    expect(() => parseHealthStatus({ status: "bad" })).toThrow(/Invalid health payload/i);
  });
});

describe("parseAgentStreamEvent", () => {
  it("parses thinking_step and hitl_interrupt events", () => {
    const stepEvent = parseAgentStreamEvent({
      type: "thinking_step",
      step: {
        id: "s1",
        node: "agent",
        label: "Inspecting tables",
        status: "running",
        timestamp: 1000,
      },
    });
    expect(stepEvent.type).toBe("thinking_step");

    const hitlEvent = parseAgentStreamEvent({
      type: "hitl_interrupt",
      interrupt: {
        interruptId: "int-1",
        toolName: "execute_write_sql",
        sql: "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102",
        summary: "Cancel order #102",
      },
    });
    expect(hitlEvent.type).toBe("hitl_interrupt");
  });

  it("rejects unknown SSE event types", () => {
    expect(() => parseAgentStreamEvent({ type: "unknown_event" })).toThrow(/Unknown SSE event/i);
  });
});

describe("parseThreadSnapshot", () => {
  it("parses valid backend thread snapshot payload", () => {
    const parsed = parseThreadSnapshot({
      threadId: "thr_123",
      exists: true,
      pendingInterrupt: {
        interruptId: "call_1",
        toolName: "execute_write_sql",
        sql: "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102",
        summary: "Review write SQL",
      },
      activeSql: {
        sql: "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102",
        kind: "write",
        attempt: 1,
        maxAttempts: 3,
        status: "pending",
      },
      activeResult: null,
      messageCount: 2,
    });

    expect(parsed.threadId).toBe("thr_123");
    expect(parsed.exists).toBe(true);
    expect(parsed.pendingInterrupt?.interruptId).toBe("call_1");
    expect(parsed.activeSql?.kind).toBe("write");
  });

  it("rejects malformed thread snapshot payload", () => {
    expect(() => parseThreadSnapshot({ threadId: 123 })).toThrow(/Invalid thread snapshot/i);
  });
});
