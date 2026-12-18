import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import Metrics from "./components/Metrics";
import { ToastProvider } from "./components/ui";

function reply(data: unknown) {
  return Promise.resolve({ ok: true, json: async () => data } as Response);
}

beforeEach(() => {
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/metrics")) {
      return reply([
        { id: 1, dataset_id: 1, name: "Net revenue", description: "total sales",
          sql: "SELECT SUM(x) FROM data", currency: "GBP" },
      ]);
    }
    if (u.includes("/api/datasets")) {
      return reply([{ id: 1, name: "retail.csv", row_count: 3, confirmed: true, columns: [] }]);
    }
    return reply([]);
  }) as unknown as typeof fetch;
});

test("lists metrics for the selected dataset and opens its SQL in the edit panel", async () => {
  render(<ToastProvider><Metrics projectId={1} /></ToastProvider>);
  expect(await screen.findByText(/Net revenue \(GBP\)/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /^edit$/i }));
  expect(screen.getByLabelText(/Metric SQL/)).toHaveValue("SELECT SUM(x) FROM data");
});
