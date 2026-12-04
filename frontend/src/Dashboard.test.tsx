import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import Dashboard from "./components/Dashboard";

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
