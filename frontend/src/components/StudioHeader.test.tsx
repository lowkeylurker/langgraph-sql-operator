import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { createNewThread } from "../lib/storage";
import { StudioHeader } from "./StudioHeader";

describe("StudioHeader", () => {
  it("renders brand, thread selector, health status, and handles actions", () => {
    const t1 = createNewThread("Session Alpha");
    const t2 = createNewThread("Session Beta");
    const onSelectThread = vi.fn();
    const onNewThread = vi.fn();
    const onToggleTheme = vi.fn();
    const onChangeTransport = vi.fn();

    render(
      <StudioHeader
        threads={[t1, t2]}
        activeThreadId={t1.threadId}
        onSelectThread={onSelectThread}
        onNewThread={onNewThread}
        themeMode="light"
        onToggleTheme={onToggleTheme}
        transportMode="demo"
        onChangeTransport={onChangeTransport}
        health={{
          kind: "connected",
          data: {
            status: "ok",
            service: "queryguard-backend",
            environment: "development",
            llm_model: "gemini-2.5-flash",
            llm_configured: false,
            langsmith_enabled: false,
          },
        }}
      />,
    );

    expect(screen.getByRole("heading", { name: /QueryGuard/i })).toBeInTheDocument();
    expect(screen.getByText(/business\.db/i)).toBeInTheDocument();
    expect(screen.getByText(/API ok/i)).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText(/Active thread/i));
    fireEvent.click(screen.getByRole("option", { name: /Session Beta/i }));
    expect(onSelectThread).toHaveBeenCalledWith(t2.threadId);

    fireEvent.click(screen.getByRole("button", { name: /New thread/i }));
    expect(onNewThread).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: /Switch to dark mode/i }));
    expect(onToggleTheme).toHaveBeenCalledTimes(1);
  });
});
