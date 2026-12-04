import { fireEvent, render, screen } from "@testing-library/react";
import ConfirmScreen from "./components/ConfirmScreen";
import { SAMPLE_DATASET } from "./sample";
import type { Dataset } from "./types";

test("confirm screen shows prefilled plain-language guesses and one Confirm", () => {
  render(<ConfirmScreen dataset={SAMPLE_DATASET} />);
  expect(screen.getByText(/UnitPrice looks like money in GBP/i)).toBeInTheDocument();
  expect(screen.getByText(/Quantity looks like a plain count/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^confirm$/i })).toBeInTheDocument();
  // Guesses are prefilled but editable: the unit selects default to the suggestion.
  expect(screen.getByLabelText(/Unit for UnitPrice/i)).toHaveValue("money");
});

test("a date column shows the detected format and a treat-as-date control", () => {
  render(<ConfirmScreen dataset={SAMPLE_DATASET} />);
  expect(screen.getByText(/This column looks like a date/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/Treat InvoiceDate as a date/i)).toBeChecked();
  expect(screen.getByLabelText(/Date format for InvoiceDate/i)).toHaveValue("iso_datetime");
});

test("category sharing lists exact values and defaults personal-name columns off", () => {
  const ds: Dataset = {
    ...SAMPLE_DATASET,
    share_category_values: false,
    columns: [
      { ...SAMPLE_DATASET.columns[0], id: 101, name: "payment", sql_type: "VARCHAR",
        values_eligible: true, share_values: true,
        category_values: ["Credit Card", "Cash"] },
      { ...SAMPLE_DATASET.columns[0], id: 102, name: "first_name", sql_type: "VARCHAR",
        values_eligible: true, share_values: false,
        category_values: ["Alice", "Bob"] },
    ],
  };
  render(<ConfirmScreen dataset={ds} />);
  // The dataset toggle carries the exact plain-words copy.
  expect(
    screen.getByText(/Let the AI see category names in short text columns/i),
  ).toBeInTheDocument();
  // The exact value names are shown (before the toggle).
  expect(screen.getByText("Credit Card, Cash")).toBeInTheDocument();
  expect(screen.getByText("Alice, Bob")).toBeInTheDocument();
  // Privacy default: a personal-looking name starts unticked; a plain column starts ticked.
  expect(screen.getByLabelText("Share payment")).toBeChecked();
  expect(screen.getByLabelText("Share first_name")).not.toBeChecked();
  // The dataset setting itself starts off.
  expect(screen.getByLabelText("Let the AI see category names")).not.toBeChecked();
});

test("an ambiguous date must be picked before Confirm is enabled", () => {
  const ds: Dataset = {
    ...SAMPLE_DATASET,
    columns: [
      {
        ...SAMPLE_DATASET.columns[2],
        name: "Ordered",
        detected_date_format: "ambiguous",
      },
    ],
  };
  render(<ConfirmScreen dataset={ds} />);
  const btn = screen.getByRole("button", { name: /^confirm$/i });
  expect(btn).toBeDisabled(); // no default for ambiguous
  expect(screen.getByText(/pick Day\/Month or Month\/Day/i)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText(/Date format for Ordered/i), {
    target: { value: "dmy" },
  });
  expect(btn).toBeEnabled();
});
