import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ThinkingSteps } from "./ThinkingSteps";

describe("ThinkingSteps", () => {
  it("renders collapsible reasoning trace with retry warn state", () => {
    render(
      <ThinkingSteps
        isStreaming={false}
        steps={[
          {
            id: "s1",
            node: "execute_read_sql",
            label: "Attempt 1 failed — self-correction triggered (1/3)",
            status: "warn",
            errorMessage: "no such column: status",
            timestamp: 1000,
          },
          {
            id: "s2",
            node: "execute_read_sql",
            label: "Attempt 2 succeeded using ord_st_cd",
            status: "done",
            timestamp: 2000,
          },
        ]}
      />,
    );

    expect(screen.getByText(/Reasoning Trace \(2 steps\)/i)).toBeInTheDocument();
    expect(screen.getByText(/no such column: status/i)).toBeInTheDocument();
    expect(screen.getByText(/Attempt 2 succeeded using ord_st_cd/i)).toBeInTheDocument();
  });

  it("applies shimmer while running and transitions label when step completes", () => {
    const { rerender } = render(
      <ThinkingSteps
        isStreaming={true}
        steps={[
          {
            id: "intent_router_1",
            node: "intent_router",
            label: "Analyzing request intent",
            status: "running",
            timestamp: 1000,
          },
        ]}
      />,
    );

    const runningLabel = screen.getByText("Analyzing request intent");
    expect(runningLabel).toHaveClass("thinking-shimmer");
    expect(runningLabel).toHaveClass("thinking-label-enter");

    rerender(
      <ThinkingSteps
        isStreaming={true}
        steps={[
          {
            id: "intent_router_1",
            node: "intent_router",
            label: "Classified intent as database_task",
            status: "done",
            timestamp: 1200,
          },
        ]}
      />,
    );

    expect(screen.queryByText("Analyzing request intent")).not.toBeInTheDocument();
    const doneLabel = screen.getByText("Classified intent as database_task");
    expect(doneLabel).not.toHaveClass("thinking-shimmer");
    expect(doneLabel).toHaveClass("thinking-label-enter");
  });
});
