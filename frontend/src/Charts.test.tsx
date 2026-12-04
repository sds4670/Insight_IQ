import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import Charts from "./components/Charts";

function reply(data: unknown) {
  return Promise.resolve({ ok: true, json: async () => data } as Response);
}

beforeEach(() => {
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("project_id")) {
      return reply([{ id: 5, dataset_id: 1, project_id: 1, title: "Revenue",
                      question: "what revenue", created_at: "2026-11-29T00:00:00Z" }]);
    }
    if (/\/api\/charts\/5$/.test(u)) {
      return reply({ id: 5, dataset_id: 1, pinned: false, title: "Revenue", question: "what revenue",
                     sql: "SELECT 1 FROM data", sentence: "Net revenue is £100.00",
                     chart: { type: "stat" }, currency: "GBP", explanation: "a sum",
                     metric_name: null, metric_description: null, data_changed: true,
                     saved_hash: "aaaa", current_hash: "bbbb",
                     prompt_version: "sql-grounding-v5", workflow_version: "bounded-repair-v3" });
    }
    return reply([]);
  }) as unknown as typeof fetch;
});

test("lists saved charts and opening one shows the sentence and data-changed notice", async () => {
  render(<Charts projectId={1} />);
  const open = await screen.findByRole("button", { name: /^open$/i });
  fireEvent.click(open);
  expect(await screen.findByText(/Net revenue is/)).toBeInTheDocument();
  expect(screen.getByText(/Data changed since this chart was saved/i)).toBeInTheDocument();
});
