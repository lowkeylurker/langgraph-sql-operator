import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SCHEMA_CATALOG } from "../lib/schemaCatalog";
import { StudioCanvas } from "./StudioCanvas";

describe("StudioCanvas", () => {
  it("switches across Data Grid, SQL Query, Graph Trace, and Schema (4) tabs", () => {
    const onTabChange = vi.fn();

    const { rerender } = render(
      <StudioCanvas
        activeTab="data"
        onTabChange={onTabChange}
        activeResult={{
          columns: ["ord_st_cd"],
          rows: [{ ord_st_cd: "DELIVERED" }],
          rowCount: 1,
        }}
        activeSql={{
          sql: "SELECT ord_st_cd FROM orders;",
          kind: "read",
          attempt: 1,
          maxAttempts: 3,
          status: "executed",
        }}
        traceSteps={[
          {
            id: "t1",
            node: "intent_router",
            label: "Classified intent as database_task",
            status: "done",
            timestamp: 1000,
          },
        ]}
        schemaTables={SCHEMA_CATALOG}
      />,
    );

    expect(screen.getByRole("cell", { name: "DELIVERED" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /Chart/i }));
    expect(onTabChange).toHaveBeenCalledWith("chart");

    rerender(
      <StudioCanvas
        activeTab="chart"
        onTabChange={onTabChange}
        activeResult={{
          columns: ["ord_st_cd", "total"],
          rows: [{ ord_st_cd: "DELIVERED", total: 100 }],
          rowCount: 1,
        }}
        activeSql={null}
        traceSteps={[]}
        schemaTables={SCHEMA_CATALOG}
      />,
    );
    expect(screen.getByRole("img", { name: /Bar chart of total by ord_st_cd/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /SQL Query/i }));
    expect(onTabChange).toHaveBeenCalledWith("sql");

    rerender(
      <StudioCanvas
        activeTab="sql"
        onTabChange={onTabChange}
        activeResult={null}
        activeSql={{
          sql: "SELECT ord_st_cd FROM orders;",
          kind: "read",
          attempt: 1,
          maxAttempts: 3,
          status: "executed",
        }}
        traceSteps={[]}
        schemaTables={SCHEMA_CATALOG}
      />,
    );
    expect(screen.getByText(/SELECT ord_st_cd FROM orders;/i)).toBeInTheDocument();

    rerender(
      <StudioCanvas
        activeTab="trace"
        onTabChange={onTabChange}
        activeResult={null}
        activeSql={null}
        traceSteps={[
          {
            id: "t1",
            node: "intent_router",
            label: "Classified intent as database_task",
            status: "done",
            timestamp: 1000,
          },
        ]}
        schemaTables={SCHEMA_CATALOG}
      />,
    );
    expect(screen.getByText(/Classified intent as database_task/i)).toBeInTheDocument();

    rerender(
      <StudioCanvas
        activeTab="schema"
        onTabChange={onTabChange}
        activeResult={null}
        activeSql={null}
        traceSteps={[]}
        schemaTables={SCHEMA_CATALOG}
      />,
    );
    expect(screen.getByText("orders")).toBeInTheDocument();
    expect(screen.getByText("ord_st_cd")).toBeInTheDocument();
  });
});
