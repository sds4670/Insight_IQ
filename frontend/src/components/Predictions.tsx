import { useEffect, useState } from "react";
import { getDataset, getExperiment, listDatasets, listExperiments, startPrediction } from "../api";
import type { Dataset, Experiment, PredictionResult } from "../types";

const VERDICT_STYLE: Record<string, string> = {
  Yes: "bg-green-100 text-green-800",
  Weakly: "bg-amber-100 text-amber-800",
  No: "bg-gray-200 text-gray-700",
};

function ResultCard({ result }: { result: PredictionResult }) {
  const tm = result.typical_miss;
  const sym: Record<string, string> = { GBP: "£", USD: "$", EUR: "€" };
  const money = (v: number) =>
    tm?.currency ? `${sym[tm.currency] ?? tm.currency + " "}${v.toLocaleString(undefined, { maximumFractionDigits: 2 })}` : String(v);
  const cols = result.features;
  return (
    <div className="mt-4 rounded border border-gray-200 p-4 text-base text-gray-900">
      <div className="flex items-center gap-3">
        <span className={`rounded px-3 py-1 text-base font-semibold ${VERDICT_STYLE[result.verdict] ?? ""}`}>
          {result.verdict === "Yes" ? "Yes — it predicts" : result.verdict === "Weakly" ? "Weakly predictive" : "No — not reliable"}
        </span>
        <span className="text-gray-600">vs baseline: {result.improvement_pct}% better</span>
      </div>
      {result.verdict_reasons.map((r) => (
        <p key={r} className="mt-2 text-gray-700">{r}</p>
      ))}
      {tm && (
        <p className="mt-3">
          Typical miss: <strong>{money(tm.value)}</strong>
          {tm.pct_of_median != null && <> ({tm.pct_of_median}% of the median)</>}
        </p>
      )}

      <h2 className="mt-4 font-semibold">What matters most</h2>
      <p className="text-base text-gray-500">Association, not cause.</p>
      <ol className="mt-1 list-decimal pl-6">
        {result.drivers.map((d) => (
          <li key={d.feature}>{d.label}</li>
        ))}
      </ol>

      {result.cautions.length > 0 && (
        <div className="mt-4 rounded bg-amber-50 p-3">
          <h2 className="font-semibold text-amber-800">Cautions</h2>
          <ul className="list-disc pl-6 text-amber-900">
            {result.cautions.map((c) => <li key={c}>{c}</li>)}
          </ul>
        </div>
      )}

      <h2 className="mt-4 font-semibold">Sample rows (actual vs predicted)</h2>
      <div className="overflow-x-auto">
        <table className="mt-1 w-full text-left text-base">
          <thead>
            <tr>
              {cols.map((c) => <th key={c} className="border-b p-1">{c}</th>)}
              <th className="border-b p-1">actual</th>
              <th className="border-b p-1">predicted</th>
            </tr>
          </thead>
          <tbody>
            {result.samples.map((row, i) => (
              <tr key={i}>
                {cols.map((c) => <td key={c} className="border-b p-1">{String(row[c])}</td>)}
                <td className="border-b p-1">{String(row.actual)}</td>
                <td className="border-b p-1">{String(row.predicted)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <details className="mt-4">
        <summary className="cursor-pointer text-accent">Details (raw metrics & export)</summary>
        <p className="mt-1 text-base text-gray-600">
          Model: {result.selected_model} · baseline: {result.baseline} · rows train/val/test:{" "}
          {result.split.train}/{result.split.val}/{result.split.test}
        </p>
        <pre className="mt-2 overflow-x-auto rounded bg-gray-50 p-2 text-base">
          {JSON.stringify(result.metrics, null, 2)}
        </pre>
        <a
          className="mt-2 inline-block text-accent underline"
          download="prediction.json"
          href={`data:application/json,${encodeURIComponent(JSON.stringify(result, null, 2))}`}
        >
          Download JSON
        </a>
      </details>
    </div>
  );
}

export default function Predictions({ projectId }: { projectId: number | null }) {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [datasetId, setDatasetId] = useState<number | null>(null);
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [task, setTask] = useState("regression");
  const [target, setTarget] = useState("");
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [current, setCurrent] = useState<Experiment | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (projectId == null) return;
    listDatasets(projectId)
      .then((ds) => { setDatasets(ds); setDatasetId((c) => c ?? ds[0]?.id ?? null); })
      .catch(() => setDatasets([]));
  }, [projectId]);

  useEffect(() => {
    if (datasetId == null) return;
    getDataset(datasetId).then((d) => {
      setDataset(d);
      setTarget((t) => t || d.columns[d.columns.length - 1]?.name || "");
    }).catch(() => setDataset(null));
    listExperiments(datasetId).then(setExperiments).catch(() => setExperiments([]));
  }, [datasetId]);

  async function run() {
    if (datasetId == null || !target) return;
    setBusy(true); setError(""); setCurrent(null);
    try {
      const { experiment_id } = await startPrediction(datasetId, { task, target, features: null });
      let exp = await getExperiment(experiment_id);
      for (let i = 0; i < 240 && exp.status === "running"; i++) {
        await new Promise((r) => setTimeout(r, 500));
        exp = await getExperiment(experiment_id);
      }
      setCurrent(exp);
      if (exp.status === "failed") setError(exp.error || "The run failed.");
      listExperiments(datasetId).then(setExperiments).catch(() => {});
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function reopen(id: number) {
    setError("");
    setCurrent(await getExperiment(id));   // reads the saved card; no retraining
  }

  return (
    <section className="max-w-3xl text-base">
      <h1 className="text-xl font-semibold text-accent">Predictions</h1>
      <p className="mt-2 text-gray-600">
        Train simple models to see whether a column can be predicted from the others.
      </p>

      <div className="mt-3 flex flex-wrap items-center gap-3">
        <label>
          <span className="text-gray-600">Dataset</span>{" "}
          <select
            aria-label="Dataset" value={datasetId ?? ""}
            onChange={(e) => { setDatasetId(e.target.value ? Number(e.target.value) : null); setTarget(""); }}
            className="rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent"
          >
            {datasets.length === 0 && <option value="">No datasets</option>}
            {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        </label>
        <label>
          <span className="text-gray-600">Task</span>{" "}
          <select aria-label="Task" value={task} onChange={(e) => setTask(e.target.value)}
            className="rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent">
            <option value="regression">predict a number</option>
            <option value="classification">predict a category</option>
          </select>
        </label>
        <label>
          <span className="text-gray-600">Target</span>{" "}
          <select aria-label="Target column" value={target} onChange={(e) => setTarget(e.target.value)}
            className="rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent">
            {(dataset?.columns ?? []).map((c) => <option key={c.id} value={c.name}>{c.name}</option>)}
          </select>
        </label>
        <button type="button" onClick={run} disabled={busy || !target}
          className="rounded bg-accent px-4 py-2 text-white hover:bg-accent-hover focus:ring-2 focus:ring-accent disabled:opacity-50">
          {busy ? "Training…" : "Run prediction"}
        </button>
      </div>

      {error && <p role="alert" className="mt-3 text-red-700">{error}</p>}
      {current?.result && <ResultCard result={current.result} />}

      {experiments.length > 0 && (
        <div className="mt-6">
          <h2 className="font-semibold">Saved experiments</h2>
          <ul className="mt-2 space-y-1">
            {experiments.map((e) => (
              <li key={e.id} className="flex items-center gap-3">
                <button type="button" onClick={() => reopen(e.id)}
                  className="text-accent underline disabled:opacity-50" disabled={e.status !== "done"}>
                  #{e.id} {e.task} → {e.target}
                </button>
                <span className="text-base text-gray-600">{e.status}{e.verdict ? ` · ${e.verdict}` : ""}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
