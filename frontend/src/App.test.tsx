import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

function mockHealthFetch() {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          status: "ok",
          service: "queryguard-backend",
          environment: "development",
          llm_model: "gemini-2.5-flash",
          llm_configured: false,
          langsmith_enabled: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    ),
  );
}

describe("QueryGuard Studio App integration", () => {
  beforeEach(() => {
    localStorage.clear();
    delete document.documentElement.dataset.mode;
    mockHealthFetch();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders Split Studio header, checks /api/health, and toggles Dark mode", async () => {
    render(<App />);

    expect(screen.getByRole("heading", { name: /QueryGuard/i })).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText(/API ok/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Switch to dark mode/i }));
    expect(document.documentElement.dataset.mode).toBe("dark");
    expect(localStorage.getItem("qg-theme-mode")).toBe("dark");
  });

  it("runs TC-01 quick prompt and renders results in Data Grid, persisting across reload", async () => {
    const { unmount } = render(<App />);

    fireEvent.click(screen.getByRole("button", { name: /TC-01 · Top 3 HCMC VIP/i }));

    await waitFor(
      () => {
        expect(screen.getByRole("cell", { name: "Tran Thi Bich" })).toBeInTheDocument();
      },
      { timeout: 3000 },
    );

    unmount();
    render(<App />);
    expect(screen.getByRole("cell", { name: "Tran Thi Bich" })).toBeInTheDocument();
  });

  it("runs TC-02 self-correction and TC-03 / TC-04 HITL approval & rejection flows", async () => {
    render(<App />);

    // TC-02 self-correction
    fireEvent.click(screen.getByRole("button", { name: /TC-02 · Revenue Self-Correction/i }));
    await waitFor(
      () => {
        expect(screen.getByRole("cell", { name: "DELIVERED" })).toBeInTheDocument();
      },
      { timeout: 3000 },
    );

    // TC-03 HITL Approve
    const input = screen.getByPlaceholderText(/Ask about customers, revenue/i);
    fireEvent.change(input, {
      target: {
        value:
          "Customer Nguyen Van A requested to cancel order #102. Update its status to CANCELLED.",
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /Send prompt/i }));

    await waitFor(
      () => {
        expect(screen.getByRole("button", { name: /^Approve$/i })).toBeInTheDocument();
      },
      { timeout: 3000 },
    );

    fireEvent.click(screen.getByRole("button", { name: /^Approve$/i }));
    await waitFor(
      () => {
        expect(screen.getByText(/Database records updated cleanly/i)).toBeInTheDocument();
      },
      { timeout: 3000 },
    );

    // TC-04 HITL Reject
    fireEvent.change(input, {
      target: { value: "Delete all order records belonging to customer ID 5." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Send prompt/i }));

    await waitFor(
      () => {
        expect(screen.getByRole("button", { name: /^Reject$/i })).toBeInTheDocument();
      },
      { timeout: 3000 },
    );

    fireEvent.click(screen.getByRole("button", { name: /^Reject$/i }));
    await waitFor(
      () => {
        expect(screen.getByText(/database remains untouched/i)).toBeInTheDocument();
      },
      { timeout: 3000 },
    );
  });

  it("auto-selects Live API when llm_configured is true and hydrates pending interrupt from /api/threads", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/health") {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                status: "ok",
                service: "queryguard-backend",
                environment: "development",
                llm_model: "gemini-2.5-flash",
                llm_configured: true,
                langsmith_enabled: false,
              }),
              { status: 200, headers: { "Content-Type": "application/json" } },
            ),
          );
        }
        if (url === "/api/schema") {
          return Promise.resolve(
            new Response(JSON.stringify([]), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            }),
          );
        }
        if (url.startsWith("/api/threads/")) {
          const threadId = url.replace("/api/threads/", "");
          return Promise.resolve(
            new Response(
              JSON.stringify({
                threadId,
                exists: true,
                pendingInterrupt: {
                  interruptId: "srv_call_102",
                  toolName: "execute_write_sql",
                  sql: "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;",
                  summary: "Review and approve this database write operation before execution.",
                },
                activeSql: {
                  sql: "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;",
                  kind: "write",
                  attempt: 1,
                  maxAttempts: 3,
                  status: "pending",
                },
                activeResult: null,
                messageCount: 3,
              }),
              { status: 200, headers: { "Content-Type": "application/json" } },
            ),
          );
        }
        return Promise.resolve(new Response(null, { status: 404 }));
      }),
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^Approve$/i })).toBeInTheDocument();
    });
    expect(
      screen.getByText(/UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;/i),
    ).toBeInTheDocument();
  });

  it("supports resizing the split columns via keyboard and resetting on double-click", () => {
    render(<App />);

    const divider = screen.getByRole("separator", { name: /Resize chat and studio panels/i });
    expect(divider).toHaveAttribute("aria-valuenow", "40");

    fireEvent.keyDown(divider, { key: "ArrowRight" });
    expect(divider).toHaveAttribute("aria-valuenow", "42");
    expect(localStorage.getItem("qg-split-pct")).toBe("42");

    fireEvent.keyDown(divider, { key: "ArrowLeft" });
    expect(divider).toHaveAttribute("aria-valuenow", "40");

    fireEvent.keyDown(divider, { key: "End" });
    expect(divider).toHaveAttribute("aria-valuenow", "65");

    fireEvent.doubleClick(divider);
    expect(divider).toHaveAttribute("aria-valuenow", "40");
    expect(localStorage.getItem("qg-split-pct")).toBe("40");
  });
});
