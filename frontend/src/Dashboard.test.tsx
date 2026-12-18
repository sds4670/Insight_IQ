import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, test, vi } from "vitest";
import Dashboard from "./components/Dashboard";

let navigateSpy: (path: string, opts?: unknown) => void;
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>("react-router-dom");
  return { ...actual, useNavigate: () => navigateSpy };
});

function reply(data: unknown) {
  return Promise.resolve({
    ok: true,
    json: async () => data,
    blob: async () => new Blob(["%PDF-1.4"], { type: "application/pdf" }),
  } as Response);
}

beforeEach(() => {
  (URL as unknown as { createObjectURL: unknown }).createObjectURL = vi.fn(() => "blob:x");
  (URL as unknown as { revokeObjectURL: unknown }).revokeObjectURL = vi.fn();
  HTMLAnchorElement.prototype.click = vi.fn();
  navigateSpy = vi.fn();
});

test("dashboard lists pinned items and exports a PDF", async () => {
  const calls: string[] = [];
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    calls.push(u);
    if (u.includes("/dashboard/pdf")) return reply(null);
    if (u.includes("/dashboard")) {
      return reply({ project_id: 1, items: [{ chart_id: 7, title: "Revenue", question: "what revenue", position: 0 }] });
    }
    return reply([]);
  }) as unknown as typeof fetch;

  render(<Dashboard projectId={1} />);
  expect(await screen.findByText("Revenue")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /export pdf/i }));
  await waitFor(() => expect(calls.some((u) => u.includes("/dashboard/pdf"))).toBe(true));
});

const BADGED_ITEM = {
  item_id: 9, chart_id: 7, dataset_id: 3, title: "Qty by month", question: "Qty by month",
  sql: "SELECT DATE_TRUNC('month', \"d\") AS period, SUM(TRY_CAST(\"qty\" AS DOUBLE)) AS value, MAX(\"d\") AS maxd FROM data GROUP BY period ORDER BY period",
  position: 0, sentence: "Qty by month", chart: { type: "line", data: [{ name: "2021-03-01", value: 22 }] },
  currency: null,
  badge: { text: "Qty: 22 in 2021-03-01, down 8.3% vs 2021-02-01", direction: "down", pct: 8.3,
    value: 22, prior_value: 24, period: "2021-03-01", prior_period: "2021-02-01" },
};
const EXPLAIN_RESULT = {
  measure_label: "Qty", period: "2021-03-01", prior_period: "2021-02-01", value: 22,
  prior_value: 24, change: -2, additive: true, currency: null,
  categories: [{ column: "country", rows: [
    { category: "France", prior: 12, current: 1, change: -11, share_pct: 550 },
  ] }],
  cautions: ["This shows where the change came from, not why it happened."],
  seconds: 0.01,
};

test("clicking a badged tile's badge opens What changed, and a contributor's Ask button navigates with the tile as the prior thread turn", async () => {
  globalThis.fetch = vi.fn((url: RequestInfo | URL, init?: RequestInit) => {
    const u = String(url);
    if (u.includes("/explain")) {
      expect(init?.method).toBe("POST");
      return reply(EXPLAIN_RESULT);
    }
    if (u.includes("/dashboard")) return reply({ project_id: 1, items: [BADGED_ITEM] });
    return reply([]);
  }) as unknown as typeof fetch;

  render(<MemoryRouter><Dashboard projectId={1} /></MemoryRouter>);
  await screen.findByRole("button", { name: /down 8\.3%/i });
  fireEvent.click(screen.getByRole("button", { name: /down 8\.3%/i }));
  await screen.findByRole("heading", { name: /what changed/i });
  expect(await screen.findByText("France")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /^ask about france$/i }));
  expect(navigateSpy).toHaveBeenCalledWith("/ask", {
    state: {
      question: "Ask about France", datasetId: 3, run: false,
      thread: [{ question: "Qty by month", sql: BADGED_ITEM.sql }],
    },
  });
});

const BAR_ITEM = {
  item_id: 20, chart_id: 20, dataset_id: 5, title: "Top 5 country by revenue",
  question: "Top 5 country by revenue", sql: "SELECT country, SUM(revenue) AS v FROM data GROUP BY country",
  position: 0, sentence: "...",
  chart: { type: "bar", x: "country", y: "v", data: [{ name: "Spain", value: 100 }, { name: "UK", value: 80 }] },
  currency: "GBP",
};
const DATASET = {
  id: 5, name: "sales.csv", row_count: 10, confirmed: true, column_count: 1,
  columns: [{ id: 1, name: "country", confirmed: true, category_values: ["Spain", "UK"] }],
  check_result: null, has_edits: false,
};

test("picking a category filter re-fetches a filtered dashboard and shows a removable chip", async () => {
  const calls: { url: string; body?: unknown }[] = [];
  globalThis.fetch = vi.fn((url: RequestInfo | URL, init?: RequestInit) => {
    const u = String(url);
    calls.push({ url: u, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (u.includes("/dashboard/filter")) {
      return reply({ project_id: 1, items: [{ ...BAR_ITEM, filtered: true, chart: { ...BAR_ITEM.chart, data: [{ name: "Spain", value: 100 }] } }] });
    }
    if (u.includes("/dashboard")) return reply({ project_id: 1, items: [BAR_ITEM] });
    if (u.match(/\/api\/datasets\/5$/)) return reply(DATASET);
    return reply([]);
  }) as unknown as typeof fetch;

  render(<MemoryRouter><Dashboard projectId={1} /></MemoryRouter>);
  const select = await screen.findByLabelText("country") as HTMLSelectElement;
  fireEvent.change(select, { target: { value: "Spain" } });

  await waitFor(() => expect(calls.some((c) => c.url.includes("/dashboard/filter"))).toBe(true));
  const filterCall = calls.find((c) => c.url.includes("/dashboard/filter"));
  expect(filterCall?.body).toEqual({
    filters: [{ dataset_id: 5, column: "country", op: "eq", value: "Spain" }],
  });
  expect(screen.queryByText("Not filtered")).not.toBeInTheDocument();   // this item WAS filtered

  const chip = await screen.findByRole("button", { name: /country = Spain/i });
  fireEvent.click(chip);
  await waitFor(() => expect(select.value).toBe(""));
});

test("while a filter is active: unfiltered items say 'Not filtered', badges are hidden, and Export PDF is disabled; clearing filters restores all three", async () => {
  const BADGED_DS = { ...DATASET, id: 3, columns: [{ id: 2, name: "region", confirmed: true, category_values: ["North"] }] };
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/dashboard/filter")) {
      return reply({ project_id: 1, items: [{ ...BADGED_ITEM, filtered: false }] });
    }
    if (u.includes("/dashboard")) return reply({ project_id: 1, items: [BADGED_ITEM] });
    if (u.match(/\/api\/datasets\/3$/)) return reply(BADGED_DS);
    return reply([]);
  }) as unknown as typeof fetch;

  render(<MemoryRouter><Dashboard projectId={1} /></MemoryRouter>);
  await screen.findByRole("button", { name: /down 8\.3%/i });   // badge visible, unfiltered
  expect(screen.getByRole("button", { name: /export pdf/i })).not.toBeDisabled();

  const select = await screen.findByLabelText("region") as HTMLSelectElement;
  fireEvent.change(select, { target: { value: "North" } });

  expect(await screen.findByText("Not filtered")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /down 8\.3%/i })).not.toBeInTheDocument();
  expect(await screen.findByText("Clear filters to see what changed.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /export pdf/i })).toBeDisabled();
  expect(screen.getByText("Clear filters to export.")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /region = North/i }));
  expect(await screen.findByRole("button", { name: /down 8\.3%/i })).toBeInTheDocument();
  expect(screen.queryByText("Not filtered")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /export pdf/i })).not.toBeDisabled();
});
