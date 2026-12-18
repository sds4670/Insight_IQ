import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { friendlyError, getSuggestions, listDatasets, uploadDataset } from "../api";
import type { Dataset } from "../types";
import Icon from "./Icon";
import PageHeader from "./PageHeader";
import { Badge, Button, Card, Chip, useToast } from "./ui";

type Recent = { question: string; ts: number };

function readRecent(): Recent[] {
  try {
    return JSON.parse(localStorage.getItem("iq_recent") || "[]");
  } catch {
    return [];
  }
}

function fmtDate(iso?: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return isNaN(+d) ? "—" : d.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

// Drag-and-drop + click-to-browse upload zone. Reuses the existing uploadDataset API and
// in-flight copy from the Datasets page's own importer -- no new backend behaviour.
function UploadZone({
  projectId, onDone,
}: { projectId: number | null; onDone: (d: Dataset) => void }) {
  const [busy, setBusy] = useState<"csv" | "xlsx" | null>(null);
  const [error, setError] = useState("");
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const toast = useToast();

  async function upload(file: File) {
    if (projectId == null) return;
    setBusy(file.name.toLowerCase().endsWith(".xlsx") ? "xlsx" : "csv");
    setError("");
    try {
      const res = await uploadDataset(projectId, file);
      if ("needs_sheet" in res) {
        setError("This workbook has more than one sheet. Open Datasets to choose one.");
        return;
      }
      toast("success", `${res.name} uploaded.`);
      onDone(res);
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(null);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  return (
    <label
      onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
      onDragLeave={() => setDragOver(false)}
      onDrop={(e) => {
        e.preventDefault(); setDragOver(false);
        const f = e.dataTransfer.files?.[0];
        if (f) upload(f);
      }}
      className={`flex min-h-[44px] cursor-pointer flex-col items-center gap-2 rounded-card border-2 border-dashed px-6 py-8 text-center transition-colors focus-within:ring-2 focus-within:ring-accent ${
        dragOver ? "border-accent bg-emerald-50" : "border-hairline bg-surface-card hover:border-accent"
      }`}
    >
      <Icon name="upload" size={26} className="text-accent" />
      {busy ? (
        <p className="text-body text-ink-secondary" role="status">
          {busy === "xlsx" ? "Importing… large Excel files can take a few minutes" : "Importing…"}
        </p>
      ) : (
        <>
          <p className="text-body text-ink-primary">Drag a CSV or Excel file here, or click to browse</p>
          <p className="text-caption text-ink-secondary">Up to 60 MB / 1M rows; Excel up to 200,000 rows</p>
        </>
      )}
      {error && <p role="alert" className="text-body text-red-700">{error}</p>}
      <input ref={inputRef} type="file" aria-label="Upload a CSV or Excel file"
        accept=".csv,text/csv,.xlsx" className="sr-only"
        disabled={busy != null}
        onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
    </label>
  );
}

export default function Home({
  projectId, onUploaded,
}: { projectId: number | null; onUploaded?: (d: Dataset) => void }) {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [datasetId, setDatasetId] = useState<number | null>(null);
  const [question, setQuestion] = useState("");
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const recent = readRecent();
  const navigate = useNavigate();
  const questionRef = useRef<HTMLInputElement>(null);

  const reload = () => {
    if (projectId == null) return;
    listDatasets(projectId)
      .then((ds) => { setDatasets(ds); setDatasetId((c) => c ?? ds[0]?.id ?? null); })
      .catch(() => setDatasets([]));
  };
  useEffect(reload, [projectId]);

  useEffect(() => {
    if (datasetId == null) { setSuggestions([]); return; }
    getSuggestions(datasetId).then(setSuggestions).catch(() => setSuggestions([]));
  }, [datasetId]);

  const current = datasets.find((d) => d.id === datasetId);

  function go(q: string, id?: number) {
    const ds = id ?? datasetId;
    if (ds == null || !q.trim()) return;
    navigate("/ask", { state: { question: q, datasetId: ds, run: true } });
  }

  // A chip runs the question only when the dataset's types are confirmed; otherwise it
  // fills the box so the owner can review before asking.
  function pickSuggestion(q: string) {
    if (current?.confirmed) go(q);
    else setQuestion(q);
  }

  return (
    <section className="mx-auto max-w-4xl">
      <PageHeader title="What do you want to know?"
        subtitle="Ask a question in plain English, or add a new dataset below." />

      <Card className="mt-4">
        <form onSubmit={(e) => { e.preventDefault(); go(question); }}>
          <label htmlFor="home-q" className="sr-only">Ask a question</label>
          <input
            id="home-q" ref={questionRef} type="text" value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={current ? `Ask a question about ${current.name}` : "Ask a question about your data"}
            className="min-h-[44px] w-full rounded-control border border-hairline p-3 text-body text-ink-primary focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent"
          />
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <label className="flex min-h-[44px] min-w-0 max-w-full items-center gap-2 rounded-control border border-hairline bg-surface-page px-3 py-2 md:min-h-[40px]">
              <Icon name="datasets" size={18} className="shrink-0 text-ink-secondary" />
              <span className="sr-only">Dataset</span>
              <select
                aria-label="Dataset"
                value={datasetId ?? ""}
                onChange={(e) => setDatasetId(e.target.value ? Number(e.target.value) : null)}
                className="min-w-0 max-w-full truncate bg-transparent text-body text-ink-primary focus:outline-none"
              >
                {datasets.length === 0 && <option value="">No datasets</option>}
                {datasets.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name} — {d.row_count} rows{d.column_count ? ` · ${d.column_count} columns` : ""}
                  </option>
                ))}
              </select>
            </label>
            <Button type="submit" disabled={datasetId == null}>
              Ask now <Icon name="chevronRight" size={16} />
            </Button>
          </div>
        </form>

        {suggestions.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="text-caption text-ink-secondary">Try asking</span>
            {suggestions.slice(0, 3).map((s) => (
              <Chip key={s} onClick={() => pickSuggestion(s)} className="max-w-[15rem]">{s}</Chip>
            ))}
          </div>
        )}
      </Card>

      <h2 className="mt-6 text-section-title font-semibold text-ink-primary">Add a dataset</h2>
      <div className="mt-2">
        <UploadZone projectId={projectId} onDone={(d) => { reload(); (onUploaded ?? (() => navigate("/confirm")))(d); }} />
      </div>

      <h2 className="mt-6 text-section-title font-semibold text-ink-primary">Your datasets</h2>
      {datasets.length === 0 ? (
        <p className="mt-2 text-body text-ink-secondary">No datasets yet. Add one above to get started.</p>
      ) : (
        <ul className="mt-2 grid gap-3 sm:grid-cols-2">
          {datasets.map((d) => (
            <li key={d.id}>
              <Card className="flex h-full flex-col">
                <div className="flex items-start justify-between gap-2">
                  <p className="min-w-0 truncate font-medium text-ink-primary" title={d.name}>{d.name}</p>
                  <Badge tone={d.confirmed ? "success" : "warning"}>{d.confirmed ? "Confirmed" : "Unconfirmed"}</Badge>
                </div>
                <p className="mt-1 text-body text-ink-secondary">
                  {d.row_count.toLocaleString()} rows{d.column_count ? ` × ${d.column_count} columns` : ""}
                </p>
                <p className="text-caption text-ink-secondary">Added {fmtDate(d.created_at)}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button variant="secondary" disabled={!d.confirmed}
                    onClick={() => { setDatasetId(d.id); questionRef.current?.focus(); }}>
                    Ask
                  </Button>
                  <Button variant="ghost" onClick={() => navigate("/datasets")}>Open</Button>
                </div>
              </Card>
            </li>
          ))}
        </ul>
      )}

      {recent[0] && (
        <p className="mt-6 text-caption text-ink-secondary">
          Last question: <button type="button" className="underline hover:text-ink-primary"
            onClick={() => navigate("/ask", { state: { question: recent[0].question, datasetId, run: false } })}>
            {recent[0].question}
          </button>
        </p>
      )}
    </section>
  );
}
