import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, test, vi } from "vitest";
import Datasets from "./components/Datasets";

function reply(data: unknown) {
  return Promise.resolve({ ok: true, status: 200, json: async () => data } as Response);
}

const DS = {
  id: 1, name: "ds.csv", row_count: 10, confirmed: true, column_count: 1,
  columns: [{ id: 1, name: "revenue" }], check_result: null, has_edits: false,
};
const TILES = [
  { title: "Total revenue", question: "What is the total revenue?",
    sql: "SELECT SUM(revenue) AS total FROM data",
    chart: { type: "stat", value: 100, display: "£100.00" },
    sentence: "Total revenue is £100.00.", currency: "GBP", subtitle: null,
    spec: { kind: "kpi", column: "revenue" } },
  { title: "Top 5 country by total revenue", question: "x", sql: "SELECT ...",
    chart: { type: "bar", data: [{ name: "UK", value: 60 }, { name: "FR", value: 40 }] },
    sentence: "Country by revenue: UK (60), FR (40).", currency: "GBP", subtitle: null,
    spec: { kind: "top5", category: "country", measure: "revenue" } },
];

let createBody: unknown = null;

beforeEach(() => {
  createBody = null;
  globalThis.fetch = vi.fn((url: RequestInfo | URL, init?: RequestInit) => {
    const u = String(url);
    if (u.includes("/dashboard/propose")) return reply({ tiles: TILES, message: null, seconds: 0.5 });
    if (u.includes("/dashboard/create")) {
      createBody = JSON.parse(String(init?.body));
      return reply({ created_chart_ids: [1] });
    }
    if (u.includes("/edit/log")) return reply([]);
    if (u.includes("/api/datasets/1/preview")) return reply({ columns: [], rows: [] });
    if (u.match(/\/api\/datasets\/1$/)) return reply(DS);
    if (u.includes("/api/datasets")) return reply([DS]);
    return reply([]);
  }) as unknown as typeof fetch;
});

async function openDataset() {
  render(<MemoryRouter><Datasets projectId={1} onUploaded={vi.fn()} /></MemoryRouter>);
  fireEvent.click(await screen.findByText("ds.csv"));
  fireEvent.click(await screen.findByRole("tab", { name: /^dashboard$/i }));
  await screen.findByRole("heading", { name: /^build dashboard$/i });
}

test("Build dashboard proposes tiles, all ticked by default, with chart previews", async () => {
  await openDataset();
  fireEvent.click(screen.getByRole("button", { name: /^build dashboard$/i }));
  await screen.findByText("£100.00");
  expect(document.querySelector(".recharts-responsive-container")).toBeInTheDocument();
  const checkboxes = screen.getAllByRole("checkbox");
  expect(checkboxes).toHaveLength(2);
  expect(checkboxes.every((c) => (c as HTMLInputElement).checked)).toBe(true);
});

test("a saved-metric KPI tile (spec.kind 'metric') renders like any other tile", async () => {
  const METRIC_TILE = { title: "net revenue", question: "net revenue", sql: "SELECT SUM(revenue) FROM data",
    chart: { type: "stat", value: 9747747.93, display: "£9,747,747.93" },
    sentence: "net revenue is £9,747,747.93.", currency: "GBP", subtitle: null,
    spec: { kind: "metric", metric_id: 1 } };
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/dashboard/propose")) return reply({ tiles: [METRIC_TILE, ...TILES], message: null, seconds: 0.1 });
    if (u.includes("/edit/log")) return reply([]);
    if (u.includes("/api/datasets/1/preview")) return reply({ columns: [], rows: [] });
    if (u.match(/\/api\/datasets\/1$/)) return reply(DS);
    if (u.includes("/api/datasets")) return reply([DS]);
    return reply([]);
  }) as unknown as typeof fetch;
  await openDataset();
  fireEvent.click(screen.getByRole("button", { name: /^build dashboard$/i }));
  await screen.findByText("£9,747,747.93");
  expect(screen.getAllByRole("checkbox")).toHaveLength(3);
});

test("unticking a tile and editing a title sends only the ticked, edited tile to create", async () => {
  await openDataset();
  fireEvent.click(screen.getByRole("button", { name: /^build dashboard$/i }));
  await screen.findByText("£100.00");

  fireEvent.click(screen.getAllByRole("checkbox")[1]);   // untick the second tile
  const titleInput = screen.getByLabelText("Title for tile 1");
  fireEvent.change(titleInput, { target: { value: "My revenue" } });

  fireEvent.click(screen.getByRole("button", { name: /^create dashboard$/i }));
  await waitFor(() => expect(createBody).not.toBeNull());
  const body = createBody as { tiles: { spec: unknown; title: string }[] };
  expect(body.tiles).toHaveLength(1);
  expect(body.tiles[0]).toEqual({ spec: { kind: "kpi", column: "revenue" }, title: "My revenue" });
  expect(await screen.findByText(/created a dashboard with 1 item/i)).toBeInTheDocument();
});

test("a date tile's change badge opens What changed and closing it returns focus to the badge", async () => {
  const DATE_TILE = { title: "Qty by month", question: "Qty by month",
    sql: "SELECT DATE_TRUNC('month', \"d\") AS period, SUM(TRY_CAST(\"qty\" AS DOUBLE)) AS value, MAX(\"d\") AS maxd FROM data GROUP BY period ORDER BY period",
    chart: { type: "line", data: [{ name: "2021-03-01", value: 22 }] },
    sentence: "Qty by month", currency: null, subtitle: null,
    spec: { kind: "date", measure: "qty", date_column: "d" },
    badge: { text: "Qty: 22 in 2021-03-01, down 8.3% vs 2021-02-01", direction: "down", pct: 8.3,
      value: 22, prior_value: 24, period: "2021-03-01", prior_period: "2021-02-01" } };
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/dashboard/explain")) return reply({
      measure_label: "Qty", period: "2021-03-01", prior_period: "2021-02-01", value: 22,
      prior_value: 24, change: -2, additive: true, currency: null, categories: [],
      cautions: ["This shows where the change came from, not why it happened."], seconds: 0.01,
    });
    if (u.includes("/dashboard/propose")) return reply({ tiles: [DATE_TILE], message: null, seconds: 0.1 });
    if (u.includes("/edit/log")) return reply([]);
    if (u.includes("/api/datasets/1/preview")) return reply({ columns: [], rows: [] });
    if (u.match(/\/api\/datasets\/1$/)) return reply(DS);
    if (u.includes("/api/datasets")) return reply([DS]);
    return reply([]);
  }) as unknown as typeof fetch;

  await openDataset();
  fireEvent.click(screen.getByRole("button", { name: /^build dashboard$/i }));
  const badgeBtn = await screen.findByRole("button", { name: /down 8\.3%/i });
  badgeBtn.focus();
  fireEvent.click(badgeBtn);   // a native button's Enter/Space activation is a click
  await screen.findByRole("heading", { name: /what changed/i });
  expect(await screen.findByText(/where the change came from/i)).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /^close$/i }));
  expect(screen.queryByRole("heading", { name: /what changed/i })).not.toBeInTheDocument();
  expect(document.activeElement).toBe(badgeBtn);
});
