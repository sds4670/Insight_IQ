import { useEffect, useRef, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Cell, Label, LabelList, Line, LineChart, Pie, PieChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import {
  createAutoDashboard, editApply, editColumn, editPreview, explainTile, friendlyError,
  getCheckExamples, getDataset, getEditLog, listDatasets, previewDataset, proposeDashboard,
  resetToOriginal, runCheck, uploadDataset,
} from "../api";
import type {
  AutoDashTile, ChartSpec, CheckFinding, CheckResult, Dataset, EditLogRow, EditPreviewResult,
  Preview, Unit,
} from "../types";
import ChangePanel from "./ChangePanel";
import Icon from "./Icon";
import PageHeader from "./PageHeader";
import { Badge, Button, Card, Tabs, TabPanel } from "./ui";

const EDIT_OPS = [
  { value: "rename", label: "Rename column" },
  { value: "drop", label: "Drop column" },
  { value: "trim", label: "Trim whitespace" },
  { value: "delete_duplicates", label: "Delete exact duplicate rows" },
  { value: "delete_missing", label: "Delete rows missing a value" },
  { value: "replace", label: "Find & replace" },
  { value: "fill", label: "Fill missing values" },
];
const OP_LABEL: Record<string, string> = Object.fromEntries(EDIT_OPS.map((o) => [o.value, o.label]));

const SEVERITY_LABEL: Record<string, string> = { high: "High", medium: "Medium", low: "Low" };
const SEVERITY_STYLE: Record<string, string> = {
  high: "bg-red-50 text-red-800", medium: "bg-amber-50 text-amber-800", low: "bg-gray-100 text-gray-700",
};
const EXAMPLE_KINDS = new Set(["missing", "whitespace", "negative", "outlier", "type_fail"]);

function FindingRow({ datasetId, f }: { datasetId: number; f: CheckFinding }) {
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<{ row_number: number; value: unknown }[] | null>(null);
  const [busy, setBusy] = useState(false);
  const canExpand = f.column != null && EXAMPLE_KINDS.has(f.kind);

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next && rows === null && f.column) {
      setBusy(true);
      try {
        const res = await getCheckExamples(datasetId, f.column, f.kind);
        setRows(res.rows);
      } catch {
        setRows([]);
      } finally {
        setBusy(false);
      }
    }
  }

  return (
    <li className="rounded-lg border border-gray-200 p-3">
      <div className="flex items-start justify-between gap-3">
        <p className="text-gray-800">{f.message}</p>
        {canExpand && (
          <button type="button" onClick={toggle} aria-expanded={open}
            className="min-h-[44px] shrink-0 rounded border border-gray-300 px-2 py-1 text-gray-700 hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0">
            {open ? "Hide examples" : "Show examples"}
          </button>
        )}
      </div>
      {open && (
        <div className="mt-2">
          {busy && <p className="text-gray-500">Loading…</p>}
          {rows && rows.length === 0 && <p className="text-gray-500">No example rows available.</p>}
          {rows && rows.length > 0 && (
            <table className="mt-1 w-full text-left">
              <thead className="text-gray-500">
                <tr><th className="pr-3 font-medium">Row</th><th className="font-medium">Value</th></tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.row_number} className="border-t border-gray-100">
                    <td className="pr-3 text-gray-600">{r.row_number}</td>
                    <td className="text-gray-800">{String(r.value ?? "(empty)")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </li>
  );
}

function CheckPanel({
  datasetId, result, loading, error, onRun,
}: { datasetId: number; result: CheckResult | null; loading: boolean; error: string; onRun: () => void }) {
  const groups = (["high", "medium", "low"] as const).map((sev) => ({
    sev, items: result?.findings.filter((f) => f.severity === sev) ?? [],
  }));
  return (
    <div className="mt-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold text-gray-900">Data check</h2>
        <button type="button" onClick={onRun} disabled={loading}
          className="min-h-[44px] rounded-lg bg-accent px-4 py-2 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50 md:min-h-0">
          {loading ? "Checking…" : "Check data"}
        </button>
      </div>
      {loading && <p className="mt-2 text-gray-600" role="status">Checking your data…</p>}
      {error && <p role="alert" className="mt-2 text-red-700">{error}</p>}
      {!loading && !error && !result && (
        <p className="mt-2 text-gray-600">Run a check to see missing values, duplicates and other issues.</p>
      )}
      {result && (
        <div className="mt-3">
          <p className="text-gray-700">
            {result.row_count.toLocaleString()} rows · {result.duplicate_rows} duplicate row{result.duplicate_rows === 1 ? "" : "s"} ·{" "}
            {result.findings.length} finding{result.findings.length === 1 ? "" : "s"}
            {result.cached ? " · showing the last saved check" : ""}
          </p>
          {result.findings.length === 0 ? (
            <p className="mt-3 text-gray-600">No issues found.</p>
          ) : (
            <div className="mt-3 flex flex-col gap-4">
              {groups.filter((g) => g.items.length > 0).map((g) => (
                <div key={g.sev}>
                  <span className={`inline-block rounded px-2 py-0.5 font-medium ${SEVERITY_STYLE[g.sev]}`}>
                    {SEVERITY_LABEL[g.sev]}
                  </span>
                  <ul className="mt-2 flex flex-col gap-2">
                    {g.items.map((f, i) => <FindingRow key={`${g.sev}-${i}`} datasetId={datasetId} f={f} />)}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function fmtDate(iso?: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return isNaN(+d) ? "—" : d.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

function EditPanel({
  dataset, onApplied,
}: { dataset: Dataset; onApplied: (d: Dataset) => void }) {
  const [op, setOp] = useState("trim");
  const [column, setColumn] = useState(dataset.columns[0]?.name ?? "");
  const [newName, setNewName] = useState("");
  const [find, setFind] = useState("");
  const [replaceTo, setReplaceTo] = useState("");
  const [caseSensitive, setCaseSensitive] = useState(true);
  const [fillValue, setFillValue] = useState("");
  const [preview, setPreview] = useState<EditPreviewResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [log, setLog] = useState<EditLogRow[]>([]);
  const [confirmingReset, setConfirmingReset] = useState(false);

  const reloadLog = () => getEditLog(dataset.id).then(setLog).catch(() => setLog([]));
  useEffect(() => { reloadLog(); }, [dataset.id]);
  useEffect(() => { setPreview(null); setError(""); setNote(""); }, [op, column, newName, find, replaceTo, caseSensitive, fillValue]);

  function body() {
    return {
      op, column: column || null, new_name: newName || null, find: find || null,
      replace_to: replaceTo || null, case_sensitive: caseSensitive, fill_value: fillValue || null,
    };
  }

  async function doPreview() {
    setBusy(true); setError(""); setNote("");
    try {
      setPreview(await editPreview(dataset.id, body()));
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(false);
    }
  }

  async function doApply() {
    setBusy(true); setError("");
    try {
      const r = await editApply(dataset.id, body());
      setNote(`Applied: ${OP_LABEL[op]} (${r.rows_affected} row${r.rows_affected === 1 ? "" : "s"} affected).`);
      setPreview(null);
      onApplied(r.dataset);
      reloadLog();
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(false);
    }
  }

  async function doReset() {
    setBusy(true); setError("");
    try {
      const d = await resetToOriginal(dataset.id);
      setNote("Reset to the original data.");
      setConfirmingReset(false);
      onApplied(d);
      reloadLog();
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(false);
    }
  }

  const needsColumn = op !== "delete_duplicates";
  const selectCls = "min-h-[44px] rounded-control border border-hairline p-2 text-body text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent md:min-h-[40px]";
  const inputCls = selectCls;

  return (
    <div className="mt-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold text-ink-primary">Edit data</h2>
        {dataset.has_edits && (
          <div className="flex items-center gap-2">
            {confirmingReset ? (
              <>
                <span className="text-body text-ink-secondary">Reset to the original upload?</span>
                <Button variant="danger" onClick={doReset} disabled={busy}>Yes, reset</Button>
                <Button variant="ghost" onClick={() => setConfirmingReset(false)}>Cancel</Button>
              </>
            ) : (
              <Button variant="danger" onClick={() => setConfirmingReset(true)}>Reset to original</Button>
            )}
          </div>
        )}
      </div>

      <div className="mt-3">
        <span className="block text-body text-ink-secondary">Operation</span>
        <div role="group" aria-label="Operation" className="mt-1 flex flex-wrap gap-1.5">
          {EDIT_OPS.map((o) => (
            <button key={o.value} type="button" aria-pressed={op === o.value} onClick={() => setOp(o.value)}
              className={`min-h-[44px] rounded-control border px-3 py-2 text-body transition-colors focus:outline-none focus:ring-2 focus:ring-accent md:min-h-[40px] ${
                op === o.value ? "border-accent bg-emerald-50 text-accent" : "border-hairline text-ink-secondary hover:border-accent hover:text-accent"
              }`}>
              {o.label}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-end gap-3">
        {needsColumn && (
          <label><span className="block text-body text-ink-secondary">Column</span>
            <select aria-label="Column" value={column} onChange={(e) => setColumn(e.target.value)} className={selectCls}>
              {dataset.columns.map((c) => <option key={c.id} value={c.name}>{c.name}</option>)}
            </select>
          </label>
        )}
        {op === "rename" && (
          <label><span className="block text-body text-ink-secondary">New name</span>
            <input aria-label="New column name" value={newName} onChange={(e) => setNewName(e.target.value)} className={inputCls} />
          </label>
        )}
        {op === "replace" && (
          <>
            <label><span className="block text-body text-ink-secondary">Find (exact value)</span>
              <input aria-label="Find value" value={find} onChange={(e) => setFind(e.target.value)} className={inputCls} />
            </label>
            <label><span className="block text-body text-ink-secondary">Replace with</span>
              <input aria-label="Replace with" value={replaceTo} onChange={(e) => setReplaceTo(e.target.value)} className={inputCls} />
            </label>
            <label className="flex min-h-[44px] items-center gap-2 text-body text-ink-secondary md:min-h-0">
              <input type="checkbox" checked={caseSensitive} onChange={(e) => setCaseSensitive(e.target.checked)} />
              Case-sensitive
            </label>
          </>
        )}
        {op === "fill" && (
          <label><span className="block text-body text-ink-secondary">Fill missing with</span>
            <input aria-label="Fill value" value={fillValue} onChange={(e) => setFillValue(e.target.value)} className={inputCls} />
          </label>
        )}
        <Button variant="secondary" onClick={doPreview} disabled={busy}>
          {busy ? "Working…" : "Preview this edit"}
        </Button>
      </div>

      {error && <p role="alert" className="mt-3 text-body text-red-700">{error}</p>}
      {note && <p className="mt-3 text-body text-ink-secondary">{note}</p>}
      {preview && (
        <Card className="mt-3 border-accent bg-emerald-50">
          <p className="text-body text-ink-primary">
            This will affect {preview.rows_affected} row{preview.rows_affected === 1 ? "" : "s"}
            {preview.columns_affected > 0 ? ` and ${preview.columns_affected} column${preview.columns_affected === 1 ? "" : "s"}` : ""}.
          </p>
          <Button className="mt-2" onClick={doApply} disabled={busy}>Confirm</Button>
        </Card>
      )}

      {log.length > 0 && (
        <div className="mt-4">
          <h3 className="text-body font-medium text-ink-primary">Edit history</h3>
          <ul className="mt-1 flex flex-col gap-1 text-body text-ink-secondary">
            {log.map((r) => (
              <li key={r.id}>
                {OP_LABEL[r.op] ?? r.op}{r.column ? ` (${r.column})` : ""} — {r.affected_count} affected — {fmtDate(r.created_at)}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

// Shared with the Dashboard page (same chart kinds, same Recharts primitives as Ask.tsx's
// Chart -- no new chart types): a real bar/line chart for "bar"/"line", a big number for
// "stat", else the plain sentence.
const TILE_COLORS = ["#1f7a5c", "#b45309", "#1d4ed8", "#be185d", "#6b7280"];

// Shared compact number format for chart axes/labels (1.2M / 450K) -- display only,
// never changes the underlying value used for sorting, filtering or badges.
function fmtNum(v: unknown): string {
  const n = typeof v === "number" ? v : Number(v);
  if (!Number.isFinite(n)) return "";
  const abs = Math.abs(n);
  if (abs >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return n.toLocaleString(undefined, { maximumFractionDigits: 1 });
}

export function TilePreview({
  chart, sentence, onSlice,
}: { chart: ChartSpec; sentence?: string; onSlice?: (column: string, value: string) => void }) {
  if (chart.type === "stat") {
    return <p className="text-kpi-value font-bold tracking-tight text-accent">{chart.display ?? String(chart.value)}</p>;
  }
  if (chart.type === "bar" && chart.data) {
    const data = chart.data.slice().sort((a, b) => b.value - a.value).slice(0, 5);
    const clickable = !!(onSlice && chart.x);
    return (
      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} layout="vertical" margin={{ top: 4, right: 28, left: 8, bottom: 4 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" horizontal={false} />
            <XAxis type="number" tick={{ fontSize: 11 }} tickFormatter={fmtNum} />
            <YAxis type="category" dataKey="name" tick={{ fontSize: 12 }} width={100} interval={0} />
            <Tooltip formatter={fmtNum} />
            <Bar dataKey="value" barSize={18} radius={[0, 4, 4, 0]}
              className={clickable ? "cursor-pointer" : undefined}
              onClick={clickable ? (d: { name?: string }) => d.name && onSlice!(chart.x!, d.name) : undefined}>
              {data.map((_, i) => <Cell key={i} fill={TILE_COLORS[i % TILE_COLORS.length]} />)}
              <LabelList dataKey="value" position="right" formatter={fmtNum} fontSize={11} fill="#374151" />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    );
  }
  if (chart.type === "pie" && chart.data) {
    const clickable = !!(onSlice && chart.x);
    const slices = chart.data.slice(0, 5);
    const total = chart.data.reduce((s, d) => s + d.value, 0);
    return (
      <div className="flex h-64 w-full items-center gap-3">
        <div className="h-full min-w-0 flex-1">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart margin={{ top: 4, right: 4, bottom: 4, left: 4 }}>
              <Pie data={slices} dataKey="value" nameKey="name" cx="50%" cy="50%"
                innerRadius={48} outerRadius={70} label={false}
                className={clickable ? "cursor-pointer" : undefined}
                onClick={clickable ? (d: { name?: string }) => d.name && onSlice!(chart.x!, d.name) : undefined}>
                {slices.map((_, i) => <Cell key={i} fill={TILE_COLORS[i % TILE_COLORS.length]} />)}
                <Label value={`${fmtNum(total)}%`} position="center"
                  style={{ fontSize: 15, fontWeight: 600, fill: "#374151" }} />
              </Pie>
              <Tooltip formatter={(v) => `${v}%`} />
            </PieChart>
          </ResponsiveContainer>
        </div>
        <ul className="w-28 shrink-0 space-y-1 text-body">
          {slices.map((s, i) => (
            <li key={s.name} className="flex items-center gap-1.5 truncate" title={s.name}>
              <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: TILE_COLORS[i % TILE_COLORS.length] }} />
              <span className="truncate text-ink-secondary">{s.name}</span>
              <span className="ml-auto shrink-0 text-ink-primary">{s.value}%</span>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  if (chart.type === "line" && chart.data) {
    const data = chart.data.slice(0, 5);
    return (
      <div className="h-48 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 4, right: 8, left: -16, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" vertical={false} />
            <XAxis dataKey="name" tick={{ fontSize: 14 }} />
            <YAxis tick={{ fontSize: 14 }} width={48} tickFormatter={fmtNum} />
            <Tooltip formatter={fmtNum} cursor={{ stroke: "#9ca3af", strokeWidth: 1, strokeDasharray: "3 3" }} />
            <Line dataKey="value" stroke="#1f7a5c" strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    );
  }
  return <p className="text-gray-600">{sentence}</p>;
}

function AutoDashboardPanel({ dataset }: { dataset: Dataset }) {
  const [tiles, setTiles] = useState<AutoDashTile[] | null>(null);
  const [checked, setChecked] = useState<Record<number, boolean>>({});
  const [titles, setTitles] = useState<Record<number, string>>({});
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [created, setCreated] = useState<number | null>(null);

  async function propose() {
    setLoading(true); setError(""); setMessage(""); setCreated(null);
    try {
      const r = await proposeDashboard(dataset.id);
      setTiles(r.tiles);
      setChecked(Object.fromEntries(r.tiles.map((_, i) => [i, true])));
      setTitles(Object.fromEntries(r.tiles.map((t, i) => [i, t.title])));
      if (r.message) setMessage(r.message);
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setLoading(false);
    }
  }

  async function create() {
    if (!tiles) return;
    setCreating(true); setError("");
    try {
      const picked = tiles
        .map((t, i) => ({ t, i }))
        .filter(({ i }) => checked[i])
        .map(({ t, i }) => ({ spec: t.spec, title: (titles[i] ?? t.title).slice(0, 200) }));
      const r = await createAutoDashboard(dataset.id, picked);
      setCreated(r.created_chart_ids.length);
      setTiles(null);
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setCreating(false);
    }
  }

  const anyChecked = tiles != null && tiles.some((_, i) => checked[i]);

  return (
    <div className="mt-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold text-gray-900">Build dashboard</h2>
        <button type="button" onClick={propose} disabled={loading}
          className="min-h-[44px] rounded-lg bg-accent px-4 py-2 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50 md:min-h-0">
          {loading ? "Proposing…" : "Build dashboard"}
        </button>
      </div>
      {loading && <p className="mt-2 text-gray-600" role="status">Looking at your data…</p>}
      {error && <p role="alert" className="mt-2 text-red-700">{error}</p>}
      {created != null && (
        <p className="mt-2 text-gray-700">
          Created a dashboard with {created} item{created === 1 ? "" : "s"}.
        </p>
      )}
      {tiles && message && <p className="mt-2 text-gray-600">{message}</p>}
      {tiles && tiles.length === 0 && !message && (
        <p className="mt-2 text-gray-600">No tiles could be proposed for this dataset.</p>
      )}
      {tiles && tiles.length > 0 && (
        <div className="mt-3">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {tiles.map((t, i) => (
              <div key={i}
                className="min-w-0 rounded-xl border border-gray-200 border-l-4 border-l-accent bg-white p-4 shadow-sm transition-shadow hover:shadow-md">
                <label className="flex min-h-[44px] items-start gap-2 md:min-h-0">
                  <input type="checkbox" className="mt-1" checked={!!checked[i]}
                    onChange={(e) => setChecked((c) => ({ ...c, [i]: e.target.checked }))} />
                  <input aria-label={`Title for tile ${i + 1}`} value={titles[i] ?? t.title}
                    onChange={(e) => setTitles((v) => ({ ...v, [i]: e.target.value }))}
                    className="min-h-[44px] min-w-0 w-full rounded-lg border border-gray-300 px-2 py-1 font-medium text-gray-900 focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0" />
                </label>
                <div className="mt-2 min-w-0">
                  <TilePreview chart={t.chart} sentence={t.sentence} />
                </div>
                {t.subtitle && <p className="mt-1 text-gray-500">{t.subtitle}</p>}
                {t.badge && (
                  <ChangePanel badge={t.badge} question={t.question} sql={t.sql}
                    datasetId={dataset.id} onLoad={() => explainTile(dataset.id, t.spec)} />
                )}
              </div>
            ))}
          </div>
          <button type="button" onClick={create} disabled={creating || !anyChecked}
            className="mt-3 min-h-[44px] rounded-lg bg-accent px-4 py-2 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50 md:min-h-0">
            {creating ? "Creating…" : "Create dashboard"}
          </button>
        </div>
      )}
    </div>
  );
}

export default function Datasets({
  projectId, onUploaded,
}: { projectId: number | null; onUploaded: (d: Dataset) => void }) {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [open, setOpen] = useState<Dataset | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [tab, setTab] = useState<"preview" | "check" | "edit" | "dashboard">("preview");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState("");
  const [busyKind, setBusyKind] = useState<"csv" | "xlsx">("csv");
  const [pick, setPick] = useState<{ file: File; sheets: { name: string; rows: number; cols: number }[] } | null>(null);
  const [checkResult, setCheckResult] = useState<CheckResult | null>(null);
  const [checkLoading, setCheckLoading] = useState(false);
  const [checkError, setCheckError] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  const reload = () => {
    if (projectId != null) listDatasets(projectId).then(setDatasets).catch(() => setDatasets([]));
  };
  useEffect(reload, [projectId]);

  async function select(id: number) {
    if (open?.id !== id) setTab("preview");
    setCheckError("");
    const [d, p] = await Promise.all([getDataset(id), previewDataset(id).catch(() => null)]);
    setOpen(d);
    setPreview(p);
    setCheckResult(d.check_result ?? null);   // auto-show the last cached result; never auto-runs
  }

  async function doCheck() {
    if (!open) return;
    setCheckLoading(true); setCheckError("");
    try {
      setCheckResult(await runCheck(open.id));
    } catch (e) {
      setCheckError(friendlyError(e));
    } finally {
      setCheckLoading(false);
    }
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
      setError(friendlyError(e));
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
      <PageHeader title="Datasets"
        actions={
          <label className="flex min-h-[44px] cursor-pointer items-center gap-2 rounded-control bg-accent px-4 py-2.5 text-white hover:bg-accent-hover focus-within:ring-2 focus-within:ring-accent md:min-h-[40px]">
            <Icon name="plus" size={18} /> {busy ? "Importing…" : "Import CSV or Excel"}
            <input ref={fileRef} type="file" accept=".csv,text/csv,.xlsx" className="sr-only"
              disabled={busy}
              onChange={(e) => e.target.files?.[0] && onPick(e.target.files[0])} />
          </label>
        } />
      {busy && (
        <p className="mt-2 text-body text-ink-secondary" role="status">
          {busyKind === "xlsx" ? "Importing… large Excel files can take a few minutes" : "Importing…"}
        </p>
      )}
      {error && <p className="mt-2 text-body text-red-700">{error}</p>}
      {summary && <p className="mt-2 text-body text-ink-secondary">{summary}</p>}

      {pick && (
        <div role="dialog" aria-modal="true" aria-label="Choose a sheet"
          className="fixed inset-0 z-20 flex items-center justify-center bg-black/30 p-4">
          <div className="w-full max-w-sm rounded-card border border-hairline bg-surface-card p-5 shadow-subtle">
            <h2 className="font-semibold text-ink-primary">This workbook has more than one sheet</h2>
            <p className="mt-1 text-body text-ink-secondary">Choose the sheet to import.</p>
            <ul className="mt-3 flex flex-col gap-2">
              {pick.sheets.map((s) => (
                <li key={s.name}>
                  <button type="button" onClick={() => onPick(pick.file, s.name)} disabled={busy}
                    className="flex min-h-[44px] w-full items-center justify-between rounded-control border border-hairline px-3 py-2 text-left text-body text-ink-primary hover:border-accent hover:text-accent focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50">
                    <span className="truncate">{s.name}</span>
                    <span className="ml-3 shrink-0 text-ink-secondary">{s.rows} × {s.cols}</span>
                  </button>
                </li>
              ))}
            </ul>
            <Button variant="secondary" className="mt-4" onClick={() => setPick(null)}>Cancel</Button>
          </div>
        </div>
      )}

      <div className="mt-4 overflow-x-auto rounded-card border border-hairline bg-surface-card shadow-subtle">
        <table className="w-full text-left">
          <thead className="bg-surface-page text-body text-ink-secondary">
            <tr>
              <th className="px-4 py-3 font-medium">Name</th>
              <th className="px-4 py-3 text-right font-medium">Rows</th>
              <th className="px-4 py-3 text-right font-medium">Columns</th>
              <th className="px-4 py-3 font-medium">Added</th>
            </tr>
          </thead>
          <tbody>
            {datasets.length === 0 && (
              <tr><td className="px-4 py-4 text-body text-ink-secondary" colSpan={4}>No datasets yet. Import a CSV to begin.</td></tr>
            )}
            {datasets.map((d) => (
              <tr key={d.id}
                onClick={() => select(d.id)}
                className={`cursor-pointer border-t border-hairline hover:bg-surface-page ${open?.id === d.id ? "bg-emerald-50" : ""}`}>
                <td className="max-w-[16rem] px-4 py-3">
                  <button type="button" title={d.name}
                    onClick={(e) => { e.stopPropagation(); select(d.id); }}
                    className="block max-w-full truncate rounded text-left font-medium text-body text-ink-primary hover:text-accent focus:outline-none focus:ring-2 focus:ring-accent">
                    {d.name}
                  </button>
                </td>
                <td className="px-4 py-3 text-right tabular-nums text-body text-ink-secondary">{d.row_count.toLocaleString()}</td>
                <td className="px-4 py-3 text-right tabular-nums text-body text-ink-secondary">{d.column_count ?? "—"}</td>
                <td className="px-4 py-3 text-body text-ink-secondary">{fmtDate(d.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {open && (() => {
        const confirmedCols = open.columns.filter((c) => c.confirmed).length;
        const TABS = [
          { id: "preview", label: "Preview" },
          { id: "check", label: "Data check" },
          { id: "edit", label: "Edit data" },
          { id: "dashboard", label: "Dashboard" },
        ] as const;
        return (
          <div className="mt-5 rounded-card border border-hairline bg-surface-card p-5 shadow-subtle">
            <div className="flex items-center gap-3">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-control bg-emerald-50 text-accent">
                <Icon name="datasets" size={18} />
              </span>
              <div className="min-w-0">
                <h2 className="truncate text-card-title font-semibold text-ink-primary" title={open.name}>{open.name}</h2>
                <p className="text-body text-ink-secondary">
                  {open.row_count.toLocaleString()} rows × {open.columns.length} columns
                </p>
              </div>
            </div>

            <div className="mt-3 flex flex-wrap gap-2">
              <Badge tone={confirmedCols === open.columns.length ? "success" : "warning"}>
                {confirmedCols}/{open.columns.length} types confirmed
              </Badge>
              {missing > 0 && <Badge tone="warning">{missing} missing value{missing === 1 ? "" : "s"}</Badge>}
              {typeIssues > 0 && <Badge tone="danger">{typeIssues} type issue{typeIssues === 1 ? "" : "s"}</Badge>}
              {emptyCols > 0 && <Badge tone="neutral">{emptyCols} empty column{emptyCols === 1 ? "" : "s"}</Badge>}
              {checkResult && (
                <Badge tone={checkResult.findings.length === 0 ? "success" : "warning"}>
                  Last check: {checkResult.findings.length} finding{checkResult.findings.length === 1 ? "" : "s"}
                </Badge>
              )}
            </div>

            <div className="mt-4">
              <Tabs tabs={TABS} active={tab} onChange={(id) => setTab(id as typeof tab)} />
            </div>

            <TabPanel id="preview" active={tab === "preview"}>
              <div className="mt-3 max-w-full overflow-x-auto">
                {preview && preview.columns.length > 0 ? (
                  <table className="w-full text-left">
                    <thead className="sticky top-0 bg-surface-card text-body text-ink-secondary">
                      <tr>
                        <th className="px-3 py-2 text-right font-medium">#</th>
                        {preview.columns.map((c) => <th key={c} className="px-3 py-2 font-medium">{c}</th>)}
                      </tr>
                    </thead>
                    <tbody>
                      {preview.rows.map((r, i) => (
                        <tr key={i} className="border-t border-hairline">
                          <td className="px-3 py-2 text-right tabular-nums text-ink-secondary">{i + 1}</td>
                          {r.map((v, j) => (
                            <td key={j} className={`px-3 py-2 text-body text-ink-primary ${typeof v === "number" ? "text-right tabular-nums" : ""}`}>
                              {String(v ?? "")}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <p className="text-body text-ink-secondary">No preview available.</p>
                )}
              </div>

              <h3 className="mt-5 text-body font-medium text-ink-primary">Column types</h3>
              <div className="mt-2 max-w-full overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="text-body text-ink-secondary">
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
              </div>
            </TabPanel>

            <TabPanel id="check" active={tab === "check"}>
              <CheckPanel datasetId={open.id} result={checkResult} loading={checkLoading}
                error={checkError} onRun={doCheck} />
            </TabPanel>

            <TabPanel id="edit" active={tab === "edit"}>
              <EditPanel dataset={open} onApplied={() => select(open.id)} />
            </TabPanel>

            <TabPanel id="dashboard" active={tab === "dashboard"}>
              <AutoDashboardPanel dataset={open} />
            </TabPanel>
          </div>
        );
      })()}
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
          className="min-h-[44px] rounded-lg border border-gray-300 p-1 focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0">
          <option value="money">money</option>
          <option value="percent">percent</option>
          <option value="count">count</option>
          <option value="none">none</option>
        </select>
      </td>
      <td className="px-3 py-2">
        <input aria-label={`Note for ${name}`} value={d} onChange={(e) => setD(e.target.value)}
          className="w-full min-h-[44px] rounded-lg border border-gray-300 p-1 focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0" />
      </td>
      <td className="px-3 py-2">
        <button type="button" onClick={() => onSave(d, u)}
          className="min-h-[44px] rounded-lg bg-accent px-3 py-1 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0">
          Save
        </button>
      </td>
    </tr>
  );
}
