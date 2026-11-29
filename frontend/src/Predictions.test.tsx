import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import Predictions from "./components/Predictions";

function reply(data: unknown) {
  return Promise.resolve({ ok: true, json: async () => data } as Response);
}

const RESULT = {
  task: "regression", target: "total_spend", features: ["orders", "country"],
  verdict: "Weakly", verdict_reasons: [], improvement_pct: 23.48,
  typical_miss: { value: 1547.79, unit: "money", currency: "GBP", pct_of_median: 229.49 },
  selected_model: "RandomForest", baseline: "DummyRegressor",
  metrics: { test_err: 1547.79, baseline_test_err: 2022.81 },
  drivers: [{ feature: "orders", label: "Orders", importance: 2473.6 },
            { feature: "country", label: "Country", importance: 88.8 }],
  cautions: ["The target is very skewed, so a single typical miss can be misleading."],
  samples: [{ orders: 7, country: "Iceland", actual: 4310, predicted: 3900 }],
  split: { train: 2603, val: 868, test: 868 },
};

let predictCalls = 0;

beforeEach(() => {
  predictCalls = 0;
  globalThis.fetch = vi.fn((url: RequestInfo | URL, init?: RequestInit) => {
    const u = String(url);
    if (u.match(/\/api\/datasets\/1\/predict/) && init?.method === "POST") {
      predictCalls += 1;
      return reply({ experiment_id: 5, status: "running" });
    }
    if (u.match(/\/api\/experiments\/5/)) {
      return reply({ id: 5, dataset_id: 1, task: "regression", target: "total_spend",
        features: ["orders", "country"], status: "done", verdict: "Weakly", error: null,
        created_at: "", result: RESULT });
    }
    if (u.match(/\/api\/datasets\/1\/experiments/)) {
      return reply([{ id: 5, dataset_id: 1, task: "regression", target: "total_spend",
        features: [], status: "done", verdict: "Weakly", error: null, created_at: "" }]);
    }
    if (u.match(/\/api\/datasets\/1$/)) {
      return reply({ id: 1, name: "customers.csv", row_count: 4339, confirmed: true,
        columns: [{ id: 1, name: "orders" }, { id: 2, name: "total_spend" }] });
    }
    if (u.match(/\/api\/datasets/)) {
      return reply([{ id: 1, name: "customers.csv", row_count: 4339, confirmed: true, columns: [] }]);
    }
    return reply([]);
  }) as unknown as typeof fetch;
});

test("runs a prediction and shows verdict, drivers and cautions", async () => {
  render(<Predictions projectId={1} />);
  const btn = await screen.findByRole("button", { name: /run prediction/i });
  await waitFor(() => expect(btn).not.toBeDisabled()); // target populated from the dataset
  fireEvent.click(btn);
  expect(await screen.findByText(/Weakly predictive/i)).toBeInTheDocument();
  expect(screen.getByText(/What matters most/i)).toBeInTheDocument();
  expect(screen.getByText("Orders")).toBeInTheDocument();
  expect(screen.getAllByText(/typical miss/i).length).toBeGreaterThan(0);
  expect(screen.getByText(/very skewed/i)).toBeInTheDocument();
  expect(screen.getByText(/Download JSON/i)).toBeInTheDocument();
});

test("reopening a saved experiment makes no predict call", async () => {
  render(<Predictions projectId={1} />);
  const reopen = await screen.findByRole("button", { name: /#5 regression/i });
  fireEvent.click(reopen);
  expect(await screen.findByText(/Weakly predictive/i)).toBeInTheDocument();
  expect(predictCalls).toBe(0); // reopen reads the saved card, no training
});
