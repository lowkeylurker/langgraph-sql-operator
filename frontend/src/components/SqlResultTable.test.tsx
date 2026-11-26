import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SqlResultTable } from "./SqlResultTable";

describe("SqlResultTable", () => {
  it("renders empty state when result is null", () => {
    render(<SqlResultTable result={null} />);
    expect(screen.getByText(/No query results yet/i)).toBeInTheDocument();
  });

  it("renders headers, rows, and NULL cell pill", () => {
    render(
      <SqlResultTable
        result={{
          columns: ["ord_st_cd", "total_revenue", "note"],
          rows: [
            { ord_st_cd: "DELIVERED", total_revenue: 16734, note: null },
          ],
          rowCount: 1,
          executionMs: 3.2,
        }}
      />,
    );

    expect(screen.getByRole("columnheader", { name: "ord_st_cd" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "DELIVERED" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "16734" })).toBeInTheDocument();
    expect(screen.getByText("NULL")).toBeInTheDocument();
    expect(screen.getByText(/1 row/i)).toBeInTheDocument();
  });
});
