import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SqlChartView } from "./SqlChartView";

describe("SqlChartView", () => {
  it("renders empty state when result is null", () => {
    render(<SqlChartView result={null} />);
    expect(screen.getByText(/No data to chart yet/i)).toBeInTheDocument();
  });

  it("renders notice when query has no numeric columns", () => {
    render(
      <SqlChartView
        result={{
          columns: ["ord_st_cd"],
          rows: [{ ord_st_cd: "DELIVERED" }],
          rowCount: 1,
        }}
      />,
    );
    expect(screen.getByText(/No numeric column found/i)).toBeInTheDocument();
  });

  it("renders bar and line charts and allows switching metric columns", () => {
    render(
      <SqlChartView
        result={{
          columns: ["ord_st_cd", "total_revenue", "order_count"],
          rows: [
            { ord_st_cd: "DELIVERED", total_revenue: 1500, order_count: 12 },
            { ord_st_cd: "SHIPPED", total_revenue: 900, order_count: 6 },
          ],
          rowCount: 2,
        }}
      />,
    );

    expect(
      screen.getByRole("img", { name: /Bar chart of total_revenue by ord_st_cd/i }),
    ).toBeInTheDocument();
    expect(screen.getByText("2,400")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Line/i }));
    expect(
      screen.getByRole("img", { name: /Line chart of total_revenue by ord_st_cd/i }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Y-axis metric column"));
    fireEvent.click(screen.getByRole("option", { name: "order_count" }));
    expect(
      screen.getByRole("img", { name: /Line chart of order_count by ord_st_cd/i }),
    ).toBeInTheDocument();
    expect(screen.getByText("18")).toBeInTheDocument();
  });
});
