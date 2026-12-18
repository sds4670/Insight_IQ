import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import Datasets from "./components/Datasets";

function reply(data: unknown, status = 200) {
  return Promise.resolve({ ok: status < 400, status, json: async () => data } as Response);
}

const DS = {
  id: 1, name: "ds.csv", row_count: 10, confirmed: true, column_count: 1,
  columns: [{ id: 1, name: "amount" }], check_result: null, has_edits: false,
};
const DS_WITH_EDITS = { ...DS, has_edits: true };

let previewCalls = 0;
let applyCalls = 0;
let resetCalls = 0;
let dsState = DS;

beforeEach(() => {
  previewCalls = 0; applyCalls = 0; resetCalls = 0; dsState = DS;
  globalThis.fetch = vi.fn((url: RequestInfo | URL, init?: RequestInit) => {
    const u = String(url);
    if (u.includes("/edit/preview")) { previewCalls += 1; return reply({ rows_affected: 3, columns_affected: 1 }); }
    if (u.includes("/edit/apply")) {
      applyCalls += 1;
      dsState = { ...dsState, has_edits: true };
      return reply({ rows_affected: 3, columns_affected: 1, dataset: dsState });
    }
    if (u.includes("/edit/reset")) { resetCalls += 1; return reply(dsState); }
    if (u.includes("/edit/log")) {
      return reply(applyCalls > 0
        ? [{ id: 1, op: "trim", column: "amount", affected_count: 3, created_at: "2026-12-01T00:00:00Z" }]
        : []);
    }
    if (u.includes("/api/datasets/1/preview")) return reply({ columns: [], rows: [] });
    if (u.match(/\/api\/datasets\/1$/)) return reply(dsState);
    if (u.includes("/api/datasets")) return reply([dsState]);
    return reply([]);
  }) as unknown as typeof fetch;
});

async function openDataset() {
  render(<Datasets projectId={1} onUploaded={vi.fn()} />);
  fireEvent.click(await screen.findByText("ds.csv"));
  fireEvent.click(await screen.findByRole("tab", { name: /^edit data$/i }));
  await screen.findByRole("heading", { name: /^edit data$/i });
}

test("preview then confirm applies the edit and refreshes the history list", async () => {
  await openDataset();
  fireEvent.click(screen.getByRole("button", { name: /^preview this edit$/i }));
  await screen.findByText(/will affect 3 rows/i);
  expect(previewCalls).toBe(1);

  fireEvent.click(screen.getByRole("button", { name: /^confirm$/i }));
  await waitFor(() => expect(applyCalls).toBe(1));
  expect(await screen.findByText(/edit history/i)).toBeInTheDocument();
  await waitFor(() => {
    const items = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(items.some((t) => /Trim whitespace\s*\(amount\)/i.test(t || ""))).toBe(true);
  });
});

test("Reset to original is hidden until an edit exists, then needs a second click to confirm", async () => {
  dsState = DS;
  await openDataset();
  expect(screen.queryByRole("button", { name: /reset to original/i })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /^preview this edit$/i }));
  await screen.findByText(/will affect 3 rows/i);
  fireEvent.click(screen.getByRole("button", { name: /^confirm$/i }));
  await waitFor(() => expect(applyCalls).toBe(1));

  const resetBtn = await screen.findByRole("button", { name: /reset to original/i });
  fireEvent.click(resetBtn);
  expect(screen.getByText(/reset to the original upload\?/i)).toBeInTheDocument();
  expect(resetCalls).toBe(0);   // not yet confirmed

  fireEvent.click(screen.getByRole("button", { name: /yes, reset/i }));
  await waitFor(() => expect(resetCalls).toBe(1));
});

test("a failed preview shows a plain error and does not apply", async () => {
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/edit/preview")) return reply({ detail: "Dataset is in use. Please try again in a moment." }, 409);
    if (u.includes("/edit/log")) return reply([]);
    if (u.includes("/api/datasets/1/preview")) return reply({ columns: [], rows: [] });
    if (u.match(/\/api\/datasets\/1$/)) return reply(DS);
    if (u.includes("/api/datasets")) return reply([DS]);
    return reply([]);
  }) as unknown as typeof fetch;
  await openDataset();
  fireEvent.click(screen.getByRole("button", { name: /^preview this edit$/i }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/dataset is in use/i);
  expect(screen.queryByRole("button", { name: /^confirm$/i })).not.toBeInTheDocument();
});
