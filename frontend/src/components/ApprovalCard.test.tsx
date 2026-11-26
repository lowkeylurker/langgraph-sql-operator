import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApprovalCard } from "./ApprovalCard";

const sampleInterrupt = {
  interruptId: "hitl_1",
  toolName: "execute_write_sql" as const,
  sql: "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;",
  summary: "Update order #102 status to CANCELLED.",
};

describe("ApprovalCard", () => {
  it("supports Approve and Reject actions", () => {
    const onDecision = vi.fn();
    render(<ApprovalCard interrupt={sampleInterrupt} disabled={false} onDecision={onDecision} />);

    fireEvent.click(screen.getByRole("button", { name: /^Approve$/i }));
    expect(onDecision).toHaveBeenCalledWith({ action: "approve" });

    fireEvent.click(screen.getByRole("button", { name: /^Reject$/i }));
    expect(onDecision).toHaveBeenCalledWith({ action: "reject" });
  });

  it("supports Edit & Approve with non-empty SQL guard", () => {
    const onDecision = vi.fn();
    render(<ApprovalCard interrupt={sampleInterrupt} disabled={false} onDecision={onDecision} />);

    fireEvent.click(screen.getByRole("button", { name: /Edit & Approve/i }));
    const editor = screen.getByLabelText(/Edit SQL statement/i);
    fireEvent.change(editor, { target: { value: "   " } });

    const runBtn = screen.getByRole("button", { name: /Run Edited SQL/i });
    expect(runBtn).toBeDisabled();

    const editedSql = "UPDATE orders SET ord_st_cd = 'SHIPPED' WHERE ord_id = 102;";
    fireEvent.change(editor, { target: { value: editedSql } });
    expect(runBtn).toBeEnabled();

    fireEvent.click(runBtn);
    expect(onDecision).toHaveBeenCalledWith({ action: "edit_approve", editedSql });
  });
});
