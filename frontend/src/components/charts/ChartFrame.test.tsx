import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ChartFrame } from "./ChartFrame";

const table = {
  columns: ["Run", "Hit rate"],
  rows: [
    ["R1", "80%"],
    ["R2", "90%"],
  ],
};

describe("ChartFrame", () => {
  it("shows a legend only for two or more series", () => {
    const { rerender } = render(
      <ChartFrame
        title="Quality"
        legend={[{ label: "R1", color: "red" }]}
        table={table}
      >
        <div>chart</div>
      </ChartFrame>,
    );
    expect(screen.queryByLabelText("Legend")).not.toBeInTheDocument();

    rerender(
      <ChartFrame
        title="Quality"
        legend={[
          { label: "R1", color: "red" },
          { label: "R2", color: "blue" },
        ]}
        table={table}
      >
        <div>chart</div>
      </ChartFrame>,
    );
    expect(screen.getByLabelText("Legend")).toHaveTextContent("R1R2");
  });

  it("switches between the chart and a table of the same numbers", async () => {
    render(
      <ChartFrame title="Quality" table={table}>
        <div>chart body</div>
      </ChartFrame>,
    );
    expect(screen.getByText("chart body")).toBeInTheDocument();

    const toggle = screen.getByRole("button", {
      name: "Show Quality as a table",
    });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(toggle);

    expect(screen.queryByText("chart body")).not.toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Hit rate" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "90%" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Show Quality as a chart" }),
    ).toHaveAttribute("aria-pressed", "true");
  });
});
