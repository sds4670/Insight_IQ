import { useEffect, useRef, useState } from "react";
import { editColumn, getDataset, listDatasets, previewDataset, uploadDataset } from "../api";
import type { Dataset, Preview, Unit } from "../types";
import Icon from "./Icon";

function fmtDate(iso?: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return isNaN(+d) ? "—" : d.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

export default function Datasets({
  projectId, onUploaded,
}: { projectId: number | null; onUploaded: (d: Dataset) => void }) {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [open, setOpen] = useState<Dataset | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [tab, setTab] = useState<"preview" | "columns">("preview");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState("");
  const [busyKind, setBusyKind] = useState<"csv" | "xlsx">("csv");
  const [pick, setPick] = useState<{ file: File; sheets: { name: string; rows: number; cols: number }[] } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const reload = () => {
    if (projectId != null) listDatasets(projectId).then(setDatasets).catch(() => setDatasets([]));
  };
  useEffect(reload, [projectId]);

  async function select(id: number) {
    setTab("preview");
    const [d, p] = await Promise.all([getDataset(id), previewDataset(id).catch(() => null)]);
    setOpen(d);
    setPreview(p);
  }

  async function onPick(file: File, sheet?: string) {
    if (projectId == null) return;
    setBusyKind(file.name.toLowerCase().endsWith(".xlsx") ? "xlsx" : "csv");
    setBusy(true); setError(""); setSummary("");
    try {
      const res = await uploadDataset(projectId, file, sheet);
      if ("needs_sheet" in res) { setPick({ file, sheets: res.sheets }); return; }
      setPick(null);
      setSummary(res.import_summary ?? "");
      onUploaded(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed.");
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  const missing = open ? open.columns.reduce((a, c) => a + c.missing_count, 0) : 0;
  const typeIssues = open ? open.columns.reduce((a, c) => a + c.failed_count, 0) : 0;
  const emptyCols = open ? open.columns.filter((c) => c.missing_count === open.row_count).length : 0;

  return (
    <section className="mx-auto max-w-5xl">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold text-gray-900">Datasets</h1>
        <label className="flex cursor-pointer items-center gap-2 rounded-lg bg-accent px-4 py-2.5 text-white hover:bg-accent-hover focus-within:ring-2 focus-within:ring-accent">
          <Icon name="plus" size={18} /> {busy ? "Importing…" : "Import CSV or Excel"}
          <input ref={fileRef} type="file" accept=".csv,text/csv,.xlsx" className="sr-only"
            disabled={busy}
            onChange={(e) => e.target.files?.[0] && onPick(e.target.files[0])} />
        </label>
      </div>
      {busy && (
        <p className="mt-2 text-gray-600" role="status">
          {busyKind === "xlsx" ? "Importing… large Excel files can take a few minutes" : "Importing…"}
        </p>
      )}
      {error && <p className="mt-2 text-red-700">{error}</p>}
      {summary && <p className="mt-2 text-gray-700">{summary}</p>}

      {pick && (
        <div role="dialog" aria-modal="true" aria-label="Choose a sheet"
          className="fixed inset-0 z-20 flex items-center justify-center bg-black/30 p-4">
          <div className="w-full max-w-sm rounded-xl border border-gray-200 bg-white p-5 shadow-lg">
            <h2 className="font-semibold text-gray-900">This workbook has more than one sheet</h2>
            <p className="mt-1 text-gray-600">Choose the sheet to import.</p>
            <ul className="mt-3 flex flex-col gap-2">
              {pick.sheets.map((s) => (
                <li key={s.name}>
                  <button type="button" onClick={() => onPick(pick.file, s.name)} disabled={busy}
                    className="flex w-full items-center justify-between rounded-lg border border-gray-200 px-3 py-2 text-left text-gray-800 hover:border-accent hover:text-accent focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50">
                    <span className="truncate">{s.name}</span>
                    <span className="ml-3 shrink-0 text-gray-500">{s.rows} × {s.cols}</span>
                  </button>
                </li>
              ))}
            </ul>
            <button type="button" onClick={() => setPick(null)}
              className="mt-4 rounded-lg border border-gray-300 px-3 py-2 text-gray-800 hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent">
              Cancel
            </button>
          </div>
        </div>
      )}

      <div className="mt-4 overflow-x-auto rounded-xl border border-gray-200 bg-white shadow-sm">
        <table className="w-full text-left">
          <thead className="bg-gray-50 text-gray-600">
            <tr>
              <th className="px-4 py-3 font-medium">Name</th>
              <th className="px-4 py-3 text-right font-medium">Rows</th>
              <th className="px-4 py-3 text-right font-medium">Columns</th>
              <th className="px-4 py-3 font-medium">Added</th>
            </tr>
          </thead>
          <tbody>
            {datasets.length === 0 && (
              <tr><td className="px-4 py-4 text-gray-600" colSpan={4}>No datasets yet. Import a CSV to begin.</td></tr>
            )}
            {datasets.map((d) => (
              <tr key={d.id}
                onClick={() => select(d.id)}
                className={`cursor-pointer border-t border-gray-100 hover:bg-gray-50 ${open?.id === d.id ? "bg-emerald-50" : ""}`}>
                <td className="max-w-[16rem] px-4 py-3">
                  <button type="button" title={d.name}
                    onClick={(e) => { e.stopPropagation(); select(d.id); }}
                    className="block max-w-full truncate rounded text-left font-medium text-gray-900 hover:text-accent focus:outline-none focus:ring-2 focus:ring-accent">
                    {d.name}
                  </button>
                </td>
                <td className="px-4 py-3 text-right tabular-nums text-gray-700">{d.row_count.toLocaleString()}</td>
                <td className="px-4 py-3 text-right tabular-nums text-gray-700">{d.column_count ?? "—"}</td>
                <td className="px-4 py-3 text-gray-700">{fmtDate(d.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {open && (
        <div className="mt-5 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-50 text-accent">
              <Icon name="datasets" size={18} />
            </span>
            <div className="min-w-0">
              <h2 className="truncate font-semibold text-gray-900" title={open.name}>{open.name}</h2>
              <p className="text-gray-500">{open.row_count.toLocaleString()} records · {open.columns.length} columns</p>
            </div>
          </div>

          <p className="mt-3 text-gray-700">
            {missing} missing value{missing === 1 ? "" : "s"} · {typeIssues} type issue{typeIssues === 1 ? "" : "s"} ·{" "}
            {emptyCols} empty column{emptyCols === 1 ? "" : "s"}
          </p>

          <div className="mt-4 flex gap-4 border-b border-gray-200">
            {(["preview", "columns"] as const).map((t) => (
              <button key={t} type="button" onClick={() => setTab(t)}
                className={`-mb-px border-b-2 px-1 py-2 capitalize focus:outline-none focus:ring-2 focus:ring-accent ${
                  tab === t ? "border-accent font-medium text-accent" : "border-transparent text-gray-600 hover:text-gray-900"
                }`}>
                {t}
              </button>
            ))}
          </div>

          {tab === "preview" ? (
            <div className="mt-3 overflow-x-auto">
              {preview && preview.columns.length > 0 ? (
                <table className="w-full text-left">
                  <thead className="text-gray-600">
                    <tr>
                      <th className="px-3 py-2 font-medium">#</th>
                      {preview.columns.map((c) => <th key={c} className="px-3 py-2 font-medium">{c}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {preview.rows.map((r, i) => (
                      <tr key={i} className="border-t border-gray-100">
                        <td className="px-3 py-2 text-gray-500">{i + 1}</td>
                        {r.map((v, j) => <td key={j} className="px-3 py-2 text-gray-800">{String(v ?? "")}</td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="text-gray-600">No preview available.</p>
              )}
            </div>
          ) : (
            <table className="mt-3 w-full text-left">
              <thead className="text-gray-600">
                <tr>
                  <th className="px-3 py-2 font-medium">Column</th>
                  <th className="px-3 py-2 font-medium">Unit</th>
                  <th className="px-3 py-2 font-medium">Note</th>
                  <th className="px-3 py-2 font-medium">Save</th>
                </tr>
              </thead>
              <tbody>
                {open.columns.map((c) => (
                  <ColumnRow key={c.id} name={c.name} unit={c.unit} description={c.description}
                    onSave={async (desc, unit) => { await editColumn(c.id, { description: desc, unit }); select(open.id); }} />
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}

function ColumnRow({
  name, unit, description, onSave,
}: { name: string; unit: Unit; description: string; onSave: (description: string, unit: Unit) => void }) {
  const [u, setU] = useState<Unit>(unit);
  const [d, setD] = useState(description);
  return (
    <tr className="border-t border-gray-100">
      <td className="px-3 py-2 font-medium text-gray-900">{name}</td>
      <td className="px-3 py-2">
        <select aria-label={`Unit for ${name}`} value={u} onChange={(e) => setU(e.target.value as Unit)}
          className="min-h-11 rounded-lg border border-gray-300 p-1 focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0">
          <option value="money">money</option>
          <option value="percent">percent</option>
          <option value="count">count</option>
          <option value="none">none</option>
        </select>
      </td>
      <td className="px-3 py-2">
        <input aria-label={`Note for ${name}`} value={d} onChange={(e) => setD(e.target.value)}
          className="w-full min-h-11 rounded-lg border border-gray-300 p-1 focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0" />
      </td>
      <td className="px-3 py-2">
        <button type="button" onClick={() => onSave(d, u)}
          className="min-h-11 rounded-lg bg-accent px-3 py-1 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0">
          Save
        </button>
      </td>
    </tr>
  );
}
