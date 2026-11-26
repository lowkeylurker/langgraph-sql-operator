import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ChatComposer } from "./ChatComposer";

describe("ChatComposer", () => {
  it("submits on Enter and allows newline on Shift+Enter", () => {
    const onSubmit = vi.fn();
    render(
      <ChatComposer
        runState={{ kind: "idle" }}
        showQuickPrompts
        onSubmit={onSubmit}
        onCancel={() => undefined}
      />,
    );

    const textarea = screen.getByPlaceholderText(/Ask about customers, revenue/i);
    fireEvent.change(textarea, { target: { value: "Top 3 VIP customers" } });
    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: true });
    expect(onSubmit).not.toHaveBeenCalled();

    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: false });
    expect(onSubmit).toHaveBeenCalledWith("Top 3 VIP customers");
  });

  it("renders Stop button while streaming", () => {
    const onCancel = vi.fn();
    render(
      <ChatComposer
        runState={{ kind: "streaming", startedAt: Date.now() }}
        showQuickPrompts={false}
        onSubmit={() => undefined}
        onCancel={onCancel}
      />,
    );

    const stopBtn = screen.getByRole("button", { name: /Stop/i });
    fireEvent.click(stopBtn);
    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});
