import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import ConfirmDialog from "./ConfirmDialog";
import { FareNotice, SyntheticChip } from "./DataNotice";
import ErrorAlert from "./ErrorAlert";

describe("ErrorAlert", () => {
  it("shows the database rule message for a 409", () => {
    render(<ErrorAlert error={new ApiError(409, "rule_violation", "Bus 7 is unavailable on 2026-12-01")} />);
    expect(screen.getByText("Rejected by a database rule")).toBeInTheDocument();
    expect(screen.getByText("Bus 7 is unavailable on 2026-12-01")).toBeInTheDocument();
  });
  it("lists field errors for a 422", () => {
    render(<ErrorAlert error={new ApiError(422, "validation_error", "Invalid request", [{ field: "description", message: "too short" }])} />);
    expect(screen.getByText("description")).toBeInTheDocument();
    expect(screen.getByText(/too short/)).toBeInTheDocument();
  });
  it("renders nothing without an error", () => {
    const { container } = render(<ErrorAlert error={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("ConfirmDialog", () => {
  it("calls onConfirm only when the confirm button is pressed and enabled", async () => {
    const onConfirm = vi.fn();
    const { rerender } = render(
      <ConfirmDialog open title="Approve?" confirmLabel="Approve" disabled onConfirm={onConfirm} onCancel={() => undefined}>
        body
      </ConfirmDialog>,
    );
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    rerender(
      <ConfirmDialog open title="Approve?" confirmLabel="Approve" onConfirm={onConfirm} onCancel={() => undefined}>
        body
      </ConfirmDialog>,
    );
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(onConfirm).toHaveBeenCalledOnce();
  });
});

describe("data labels", () => {
  it("labels synthetic data and synthetic fares", () => {
    render(
      <>
        <SyntheticChip />
        <FareNotice />
      </>,
    );
    expect(screen.getByText("Synthetic data")).toBeInTheDocument();
    expect(screen.getByTestId("fare-notice")).toHaveTextContent(/illustrative synthetic values/);
    expect(screen.getByTestId("fare-notice")).toHaveTextContent(/not BMTC fares/);
  });
});
