import { render, screen } from "@testing-library/react";

import { StatusChip } from "./StatusChip";

describe("StatusChip", () => {
  it("shows progress while processing", () => {
    render(<StatusChip status="embedding" progress={60} />);
    expect(screen.getByText("Embedding")).toBeInTheDocument();
    expect(screen.getByText("60%")).toBeInTheDocument();
  });

  it("shows ready and failed states", () => {
    const { rerender } = render(<StatusChip status="ready" />);
    expect(screen.getByText("Ready")).toBeInTheDocument();
    rerender(<StatusChip status="failed" />);
    expect(screen.getByText("Failed")).toBeInTheDocument();
  });
});
