import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import Datasets from "./components/Datasets";

function reply(data: unknown, status = 200) {
  return Promise.resolve({ ok: status < 400, status, json: async () => data } as Response);
}

const SHEETS = { detail: { needs_sheet: true, sheets: [
  { name: "Alpha", rows: 2, cols: 1 }, { name: "Beta", rows: 3, cols: 2 }] } };
const DONE = { id: 1, name: "book.xlsx - Beta", row_count: 2, column_count: 2, columns: [],
  import_summary: "Imported: 2 rows, 2 columns, 0 error cells, 0 formula cells without a cached value, 0 merged cells." };

let uploads = 0;

beforeEach(() => {
  uploads = 0;
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/api/datasets/upload")) {
      uploads += 1;
      return uploads === 1 ? reply(SHEETS, 409) : reply(DONE);
    }
    if (u.includes("/api/datasets")) return reply([]);
    return reply([]);
  }) as unknown as typeof fetch;
});

function fileInput() {
  return document.querySelector('input[type="file"]') as HTMLInputElement;
}

test("a multi-sheet .xlsx shows the picker, then the chosen sheet imports with a summary", async () => {
  const onUploaded = vi.fn();
  render(<Datasets projectId={1} onUploaded={onUploaded} />);

  fireEvent.change(fileInput(), { target: { files: [new File(["x"], "book.xlsx")] } });

  // Picker modal lists both sheets with rows x cols.
  const dialog = await screen.findByRole("dialog", { name: /choose a sheet/i });
  expect(dialog).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Alpha/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Beta.*3.*2/ })).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /Beta/ }));

  await waitFor(() => expect(onUploaded).toHaveBeenCalledWith(DONE));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByText(/Imported: 2 rows, 2 columns/)).toBeInTheDocument();
  expect(uploads).toBe(2);                          // first (no sheet) -> 409, second (Beta) -> 200
});

test("the upload control accepts .xlsx", () => {
  render(<Datasets projectId={1} onUploaded={vi.fn()} />);
  expect(fileInput().accept).toContain(".xlsx");
});

test("while an xlsx import is in flight, a long-wait message shows and the input is disabled", async () => {
  let resolveUpload!: (r: Response) => void;
  globalThis.fetch = vi.fn((url: RequestInfo | URL) => {
    const u = String(url);
    if (u.includes("/api/datasets/upload")) return new Promise<Response>((res) => { resolveUpload = res; });
    return reply([]);
  }) as unknown as typeof fetch;

  render(<Datasets projectId={1} onUploaded={vi.fn()} />);
  fireEvent.change(fileInput(), { target: { files: [new File(["x"], "book.xlsx")] } });

  expect(await screen.findByText(/large Excel files can take a few minutes/i)).toBeInTheDocument();
  expect(fileInput().disabled).toBe(true);                     // control disabled during flight

  resolveUpload({ ok: true, status: 200, json: async () => DONE } as Response);
  await waitFor(() => expect(screen.queryByText(/large Excel files/i)).not.toBeInTheDocument());
});
