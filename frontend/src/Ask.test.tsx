import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import Ask from "./components/Ask";

function reply(data: unknown) {
  return Promise.resolve({ ok: true, json: async () => data } as Response);
}

beforeEach(() => {
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/api/ask")) {
      return reply({
        sentence: "Net revenue is £100.00",
        chart: { type: "stat", display: "£100.00" },
        sql: "SELECT 1 FROM data", explanation: "a sum", currency: "GBP",
        clarification: null,
        versions: { prompt: "sql-grounding-v1", workflow: "bounded-repair-v1" },
      });
    }
    if (u.includes("/api/datasets")) {
      return reply([{ id: 1, name: "retail.csv", row_count: 3, confirmed: true, columns: [] }]);
    }
    return reply([]);
  }) as unknown as typeof fetch;
});

test("asks a question and shows the answer sentence and SQL", async () => {
  render(<Ask projectId={1} />);
  const input = await screen.findByLabelText(/your question/i);
  fireEvent.change(input, { target: { value: "total revenue" } });
  fireEvent.click(screen.getByRole("button", { name: /^ask$/i }));
  expect(await screen.findByText(/Net revenue is/)).toBeInTheDocument();
  expect(screen.getByText(/SELECT 1 FROM data/)).toBeInTheDocument();
});

test("clarification shows choice buttons and picking one re-asks with the choice", async () => {
  const bodies: Array<Record<string, unknown>> = [];
  const versions = { prompt: "sql-grounding-v3", workflow: "bounded-repair-v3" };
  globalThis.fetch = vi.fn((url: RequestInfo | URL, init?: RequestInit) => {
    const u = String(url);
    if (u.includes("/api/ask")) {
      bodies.push(JSON.parse(String(init?.body)));
      if (bodies.length === 1) {
        return reply({
          sentence: "Which period?", chart: { type: "none" }, sql: null, explanation: "",
          currency: null, clarification: "Which period?", choices: ["2010", "2011"], versions,
        });
      }
      return reply({
        sentence: "Net revenue is £100.00", chart: { type: "stat", display: "£100.00" },
        sql: "SELECT 1 FROM data", explanation: "a sum", currency: "GBP",
        clarification: null, choices: null, versions,
      });
    }
    if (u.includes("/api/datasets")) {
      return reply([{ id: 1, name: "retail.csv", row_count: 3, confirmed: true, columns: [] }]);
    }
    return reply([]);
  }) as unknown as typeof fetch;

  render(<Ask projectId={1} />);
  const input = await screen.findByLabelText(/your question/i);
  fireEvent.change(input, { target: { value: "revenue" } });
  fireEvent.click(screen.getByRole("button", { name: /^ask$/i }));

  const pick = await screen.findByRole("button", { name: "2011" });
  fireEvent.click(pick);
  expect(await screen.findByText(/Net revenue is/)).toBeInTheDocument();
  expect(bodies[1].clarification_choice).toBe("2011");
  expect(bodies[1].question).toBe("revenue");
});
