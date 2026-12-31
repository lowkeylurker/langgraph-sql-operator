import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MessageBubble } from "./MessageBubble";

describe("MessageBubble markdown rendering", () => {
  it("renders GFM tables, headings, blockquotes, links, and task lists with styled elements", () => {
    const markdown = [
      "## Revenue Summary",
      "",
      "| Status | Revenue |",
      "| :--- | ---: |",
      "| DELIVERED | 1250000 |",
      "| PENDING | 350000 |",
      "",
      "> Grounded in `business.db`",
      "",
      "- [x] Verified schema",
      "- Read [docs](https://example.com)",
    ].join("\n");

    render(
      <MessageBubble
        message={{
          id: "ast_md_1",
          role: "assistant",
          content: markdown,
          createdAt: 1000,
        }}
        isStreaming={false}
        isApprovalDisabled={false}
        onHitlDecision={vi.fn()}
      />,
    );

    expect(screen.getByRole("heading", { level: 2, name: "Revenue Summary" })).toBeInTheDocument();
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Status" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "DELIVERED" })).toBeInTheDocument();
    expect(screen.getByText(/Grounded in/i).closest("blockquote")).toBeInTheDocument();
    expect(screen.getByRole("checkbox")).toBeChecked();
    expect(screen.getByRole("link", { name: "docs" })).toHaveAttribute(
      "href",
      "https://example.com",
    );
  });
});
