import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import Datasets from "./components/Datasets";

function reply(data: unknown) {
  return Promise.resolve({ ok: true, status: 200, json: async () => data } as Response);
}

const DS_NO_CACHE = {
  id: 1, name: "ds.csv", row_count: 10, confirmed: true, column_count: 1,
  columns: [{ id: 1, name: "amount" }], check_result: null,
};
const RESULT = {
  row_count: 10, column_count: 1, duplicate_rows: 0, date_ranges: [], truncated: false,
  seconds: 0.5, cached: false,
  findings: [{ severity: "high", kind: "type_fail", column: "amount", count: 2,
    message: "2 values in amount do not match its type and were dropped." },
    { severity: "medium", kind: "whitespace", column: "amount", count: 1,
      message: "1 values in amount have extra leading or trailing spaces." }],
};

let checkCalls = 0;

beforeEach(() => {
  checkCalls = 0;
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/check/examples")) {
      return reply({ rows: [{ row_number: 3, value: " 1 " }] });
    }
    if (u.includes("/check") && (url as Request).method !== "GET") {
      checkCalls += 1;
      return reply(RESULT);
    }
    if (u.match(/\/api\/datasets\/1$/)) return reply(DS_NO_CACHE);
    if (u.includes("/api/datasets/1/preview")) return reply({ columns: [], rows: [] });
    if (u.includes("/api/datasets")) return reply([DS_NO_CACHE]);
    return reply([]);
  }) as unknown as typeof fetch;
});

test("opening a dataset does not auto-run a check; clicking Check data runs it and groups findings by severity", async () => {
  render(<Datasets projectId={1} onUploaded={vi.fn()} />);
  fireEvent.click(await screen.findByText("ds.csv"));
  fireEvent.click(await screen.findByRole("tab", { name: /^data check$/i }));
  await screen.findByText(/Run a check to see/i);
  expect(checkCalls).toBe(0);                                  // no auto-run on open

  fireEvent.click(screen.getByRole("button", { name: /^check data$/i }));
  await screen.findByText(/2 values in amount do not match/i);
  expect(checkCalls).toBe(1);
  expect(screen.getByText("High")).toBeInTheDocument();
  expect(screen.getByText("Medium")).toBeInTheDocument();
});

test("expanding a finding fetches and shows example rows", async () => {
  render(<Datasets projectId={1} onUploaded={vi.fn()} />);
  fireEvent.click(await screen.findByText("ds.csv"));
  fireEvent.click(await screen.findByRole("tab", { name: /^data check$/i }));
  await screen.findByText(/Run a check to see/i);
  fireEvent.click(screen.getByRole("button", { name: /^check data$/i }));
  await screen.findByText(/2 values in amount do not match/i);

  fireEvent.click(screen.getAllByRole("button", { name: /show examples/i })[0]);
  await waitFor(() => {
    const cells = screen.getAllByRole("cell").map((c) => c.textContent);
    expect(cells).toContain(" 1 ");
  });
});
