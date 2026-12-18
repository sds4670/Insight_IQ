import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, test, vi } from "vitest";
import Predictions, { verdictBody, verdictHeadline } from "./components/Predictions";

function reply(data: unknown, status = 200) {
  return Promise.resolve({ ok: status < 400, status, json: async () => data } as Response);
}

const DATASET = {
  id: 1, name: "ds", row_count: 30, confirmed: true, columns: [
    { id: 1, name: "d", sql_type: "TIMESTAMP" },
    { id: 2, name: "v", sql_type: "BIGINT" },
  ],
};
const FORECAST = {
  periods: ["2020-01-01", "2020-02-01"], values: [10, 12],
  future_periods: ["2020-03-01", "2020-04-01", "2020-05-01", "2020-06-01", "2020-07-01", "2020-08-01"],
  future: [13, 14, 15, 16, 17, 18], future_low: [11, 12, 13, 14, 15, 16],
  future_high: [15, 16, 17, 18, 19, 20], baseline_mae: 5, ridge_mae: 2, improvement: 0.6,
  verdict: "Yes", interval: 2, holdout: 6, dropped_partial: false,
  sentence: "unused by the component", notes: [],
};
const ANOMALY = {
  periods: ["2020-01-01", "2020-02-01", "2020-03-01"], values: [10, 11, 99],
  flagged_periods: ["2020-03-01"],
  table: [{ period: "2020-03-01", value: 99, expected: 10.5, pct_deviation: 842.86 }],
  dropped_partial: false, sentence: "unused by the component", notes: [],
};

beforeEach(() => {
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/forecast")) return reply(FORECAST);
    if (u.includes("/anomaly")) return reply(ANOMALY);
    if (u.includes("/experiments")) return reply([]);
    if (u.match(/\/api\/datasets\/1$/)) return reply(DATASET);
    if (u.includes("/api/datasets")) return reply([{ id: 1, name: "ds", row_count: 30, confirmed: true, columns: [] }]);
    return reply([]);
  }) as unknown as typeof fetch;
});

async function pickTask(label: string) {
  render(<Predictions projectId={1} />);
  await screen.findByLabelText(/task/i);
  fireEvent.change(screen.getByLabelText(/task/i), { target: { value: label } });
}

describe("verdictHeadline (one small function, tested per branch)", () => {
  test("Yes", () => expect(verdictHeadline("Yes")).toBe("Yes, this can be predicted fairly well."));
  test("Weakly", () => expect(verdictHeadline("Weakly")).toBe("A little."));
  test("No", () => expect(verdictHeadline("No")).toBe("No."));
});

describe("verdictBody", () => {
  test("Yes: no extra sentence, no caution", () =>
    expect(verdictBody("Yes")).toEqual({ extra: null, caution: null }));
  test("Weakly: qualifier + caution", () =>
    expect(verdictBody("Weakly")).toEqual({
      extra: "Better than guessing, but not by much.", caution: "Don't rely on it for big decisions.",
    }));
  test("No: plain refusal, no caution", () =>
    expect(verdictBody("No")).toEqual({
      extra: "This data can't predict this better than a simple guess.", caution: null,
    }));
});

test("forecast task shows the plain headline, a future row, and the collapsed 'How we checked'", async () => {
  await pickTask("forecast");
  expect(await screen.findByLabelText(/date column/i)).toBeInTheDocument();   // series inputs appear
  fireEvent.click(screen.getByRole("button", { name: /^run$/i }));
  expect(await screen.findByText(/Next 6 periods: about 13/i)).toBeInTheDocument();
  expect(screen.getByText(/rough guide/i)).toBeInTheDocument();
  expect(screen.getByText("2020-08-01")).toBeInTheDocument();                 // a future-period row
  expect(screen.getByText(/how we checked/i).closest("details")).not.toHaveAttribute("open");
  expect(screen.getByText(/held back/i)).toBeInTheDocument();                 // present in DOM (collapsed)
});

test("anomaly task runs and shows the plain headline and table", async () => {
  await pickTask("anomaly");
  fireEvent.click(screen.getByRole("button", { name: /^run$/i }));
  expect(await screen.findByText(/1 period looks? unusual compared with the periods around them/i)).toBeInTheDocument();
  expect(screen.getByText("842.86%")).toBeInTheDocument();                    // % difference in the table
  expect(screen.getByText(/under 2 years of data, seasonal peaks can look unusual/i)).toBeInTheDocument();
});

test("anomaly caveat is hidden when the series has >= 24 periods", async () => {
  const many = { ...ANOMALY, periods: Array.from({ length: 24 }, (_, i) => `2020-${i + 1}`),
    values: Array.from({ length: 24 }, () => 10), flagged_periods: [], table: [] };
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/anomaly")) return reply(many);
    if (u.includes("/experiments")) return reply([]);
    if (u.match(/\/api\/datasets\/1$/)) return reply(DATASET);
    if (u.includes("/api/datasets")) return reply([{ id: 1, name: "ds", row_count: 30, confirmed: true, columns: [] }]);
    return reply([]);
  }) as unknown as typeof fetch;
  await pickTask("anomaly");
  fireEvent.click(screen.getByRole("button", { name: /^run$/i }));
  await screen.findByText(/0 periods look unusual/i);
  expect(screen.queryByText(/under 2 years of data/i)).not.toBeInTheDocument();
});
