import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, test, vi } from "vitest";
import Ask from "./components/Ask";
import { ToastProvider } from "./components/ui";

function reply(data: unknown) {
  return Promise.resolve({ ok: true, json: async () => data } as Response);
}

function renderAsk() {
  return render(<MemoryRouter><ToastProvider><Ask projectId={1} /></ToastProvider></MemoryRouter>);
}

const STAT = {
  sentence: "Net revenue is £100.00",
  chart: { type: "stat", display: "£100.00" },
  sql: "SELECT 1 FROM data", explanation: "a sum", currency: "GBP",
  clarification: null,
  versions: { prompt: "sql-grounding-v1", workflow: "bounded-repair-v1" },
};

const SUGGESTIONS = ["Total revenue by region", "How many records are there?"];

function mockAnswer(answer: unknown, confirmed = true) {
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/api/ask")) return reply(answer);
    if (u.includes("/suggestions")) return reply({ suggestions: SUGGESTIONS });
    if (u.includes("/api/datasets")) {
      return reply([{ id: 1, name: "retail.csv", row_count: 3, confirmed, columns: [] }]);
    }
    return reply([]);
  }) as unknown as typeof fetch;
}

beforeEach(() => mockAnswer(STAT));

async function askOnce(q = "total revenue") {
  const input = await screen.findByLabelText(/your question/i);
  fireEvent.change(input, { target: { value: q } });
  fireEvent.click(screen.getByRole("button", { name: /^ask$/i }));
  return screen.findByText(/Net revenue is/);
}

test("asks a question and shows the answer sentence and SQL (behind the collapsed Show SQL)", async () => {
  renderAsk();
  await askOnce();
  // SQL is behind the collapsed "Show SQL" details element.
  expect(screen.getByText(/SELECT 1 FROM data/)).not.toBeVisible();
  fireEvent.click(screen.getByText(/^show sql$/i));
  expect(screen.getByText(/SELECT 1 FROM data/)).toBeInTheDocument();
});

test("Save to charts is not visible by default but is reachable from the ⋯ menu", async () => {
  renderAsk();
  await askOnce();
  expect(screen.queryByRole("button", { name: /save to charts/i })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /more actions/i }));
  expect(screen.getByRole("button", { name: /save to charts/i })).toBeInTheDocument();
});

test("Show SQL is collapsed by default and reveals the SQL when clicked", async () => {
  renderAsk();
  await askOnce();
  expect(screen.getByText(/SELECT 1 FROM data/)).not.toBeVisible();
  fireEvent.click(screen.getByText(/^show sql$/i));
  expect(screen.getByText(/SELECT 1 FROM data/)).toBeInTheDocument();
});

test("a cached answer notes 'no AI call' under Show SQL; a fresh answer does not", async () => {
  mockAnswer({ ...STAT, cached: true });
  renderAsk();
  await askOnce();
  fireEvent.click(screen.getByText(/^show sql$/i));
  expect(screen.getByText(/Saved answer: no AI call/i)).toBeInTheDocument();
});

test("a fresh (uncached) answer does not show the 'no AI call' note", async () => {
  mockAnswer({ ...STAT, cached: false });
  renderAsk();
  await askOnce();
  fireEvent.click(screen.getByText(/^show sql$/i));
  expect(screen.queryByText(/no AI call/i)).not.toBeInTheDocument();
});

test("Visualization selector is not visible by default but is reachable from the ⋯ menu", async () => {
  mockAnswer({
    sentence: "Revenue by month: Jan (£1.00), Feb (£2.00).",
    chart: { type: "bar", x: "month", y: "revenue",
      data: [{ name: "Jan", value: 1 }, { name: "Feb", value: 2 }] },
    sql: "SELECT month, SUM(revenue) FROM data GROUP BY month", explanation: "", currency: "GBP",
    clarification: null, versions: { prompt: "sql-grounding-v1", workflow: "bounded-repair-v1" },
  });
  renderAsk();
  const input = await screen.findByLabelText(/your question/i);
  fireEvent.change(input, { target: { value: "revenue by month" } });
  fireEvent.click(screen.getByRole("button", { name: /^ask$/i }));
  await screen.findByText(/Revenue by month/);
  expect(screen.queryByLabelText(/visualization/i)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /more actions/i }));
  expect(screen.getByLabelText(/visualization/i)).toBeInTheDocument();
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
    if (u.includes("/suggestions")) return reply({ suggestions: [] });
    if (u.includes("/api/datasets")) {
      return reply([{ id: 1, name: "retail.csv", row_count: 3, confirmed: true, columns: [] }]);
    }
    return reply([]);
  }) as unknown as typeof fetch;

  renderAsk();
  const input = await screen.findByLabelText(/your question/i);
  fireEvent.change(input, { target: { value: "revenue" } });
  fireEvent.click(screen.getByRole("button", { name: /^ask$/i }));

  const pick = await screen.findByRole("button", { name: "2011" });
  fireEvent.click(pick);
  expect(await screen.findByText(/Net revenue is/)).toBeInTheDocument();
  expect(bodies[1].clarification_choice).toBe("2011");
  expect(bodies[1].question).toBe("revenue");
});

test("explain lines show and a next-question chip asks a thread follow-up", async () => {
  const bodies: Array<Record<string, unknown>> = [];
  globalThis.fetch = vi.fn((url: RequestInfo | URL, init?: RequestInit) => {
    const u = String(url);
    if (u.includes("/api/ask")) {
      bodies.push(JSON.parse(String(init?.body)));
      return reply({ ...STAT, explain: ["3 groups in total.", "Highest: UK at £100.00."],
        next_questions: ["Revenue by Channel"] });
    }
    if (u.includes("/suggestions")) return reply({ suggestions: [] });
    if (u.includes("/api/datasets")) {
      return reply([{ id: 1, name: "retail.csv", row_count: 3, confirmed: true, columns: [] }]);
    }
    return reply([]);
  }) as unknown as typeof fetch;

  renderAsk();
  await askOnce();
  expect(screen.getByText("Explain this answer")).toBeInTheDocument();
  expect(screen.getByText(/3 groups in total/)).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Revenue by Channel" }));
  await screen.findByText(/Net revenue is/);
  expect(bodies.length).toBe(2);
  expect(bodies[1].question).toBe("Revenue by Channel");
  expect((bodies[1].thread as unknown[]).length).toBe(1);   // prior turn carried as context
});

test("a suggestion chip on a confirmed dataset runs the question (issues an ask)", async () => {
  renderAsk();
  const chip = await screen.findByRole("button", { name: "Total revenue by region" });
  fireEvent.click(chip);
  // The question was asked (the answer rendered), not merely placed in the box.
  expect(await screen.findByText(/Net revenue is/)).toBeInTheDocument();
});

test("a suggestion chip on an unconfirmed dataset only fills the box", async () => {
  mockAnswer(STAT, false);
  renderAsk();
  const chip = await screen.findByRole("button", { name: "Total revenue by region" });
  fireEvent.click(chip);
  const input = await screen.findByLabelText(/your question/i);
  expect((input as HTMLInputElement).value).toBe("Total revenue by region");
  expect(screen.queryByText(/Net revenue is/)).not.toBeInTheDocument();
});

test("a currency-change question is intercepted: it sets the project's currency, never calls /api/ask", async () => {
  const calls: { url: string; method: string }[] = [];
  globalThis.fetch = vi.fn((url: RequestInfo | URL, init?: RequestInit) => {
    const u = String(url);
    calls.push({ url: u, method: init?.method ?? "GET" });
    if (u.includes("/currency/parse")) return reply({ currency: "USD" });
    if (u.includes("/currency")) return reply({ id: 1, name: "Default", is_default: true, display_currency: "USD" });
    if (u.includes("/api/ask")) return reply(STAT);
    if (u.includes("/suggestions")) return reply({ suggestions: SUGGESTIONS });
    if (u.includes("/api/datasets")) {
      return reply([{ id: 1, name: "retail.csv", row_count: 3, confirmed: true, columns: [] }]);
    }
    return reply([]);
  }) as unknown as typeof fetch;

  renderAsk();
  const input = await screen.findByLabelText(/your question/i);
  fireEvent.change(input, { target: { value: "show this in dollars instead" } });
  fireEvent.click(screen.getByRole("button", { name: /^ask$/i }));

  await waitFor(() => expect(calls.some((c) => c.url.includes("/currency") && c.method === "PUT")).toBe(true));
  expect(calls.some((c) => c.url.includes("/api/ask"))).toBe(false);
});
