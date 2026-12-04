import { useEffect, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import {
  anomalyMetric, forecastMetric, getDataset, getExperiment, listDatasets, listExperiments,
  startPrediction,
} from "../api";
import type { AnomalyResult, Dataset, Experiment, ForecastResult, PredictionResult } from "../types";

const SERIES_TASKS = new Set(["forecast", "anomaly"]);
const nf = (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 2 });

function ForecastCard({ r }: { r: ForecastResult }) {
  const data = [
    ...r.periods.map((p, i) => ({ name: p, value: r.values[i] })),
    ...r.future_periods.map((p, i) => ({ name: p, forecast: r.future[i] })),
  ];
  return (
    <div className="mt-4 rounded border border-gray-200 p-4 text-base text-gray-900">
      <div className="flex flex-wrap items-center gap-3">
        <span className={`rounded px-3 py-1 font-semibold ${VERDICT_STYLE[r.verdict] ?? ""}`}>
          {r.verdict === "Yes" ? "Yes — useful" : r.verdict === "Weakly" ? "Weakly useful" : "No — unreliable"}
        </span>
        <span className="text-gray-600">vs seasonal baseline: {Math.round(r.improvement * 100)}% better MAE</span>
      </div>
      <p className="mt-2 text-gray-800">{r.sentence}</p>
      <div className="mt-3 h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data}>
            <CartesianGrid strokeDasharray="3 3" stroke="#eef0f1" />
            <XAxis dataKey="name" tick={{ fontSize: 14 }} /><YAxis tick={{ fontSize: 14 }} /><Tooltip />
            <Line dataKey="value" stroke="#1f7a5c" strokeWidth={2} dot={false} name="history" />
            <Line dataKey="forecast" stroke="#b45309" strokeWidth={2} strokeDasharray="5 4" dot name="forecast" />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full text-left text-base">
          <thead><tr>
            <th className="border-b p-1">period</th><th className="border-b p-1 text-right">forecast</th>
            <th className="border-b p-1 text-right">low</th><th className="border-b p-1 text-right">high</th>
          </tr></thead>
          <tbody>
            {r.future_periods.map((p, i) => (
              <tr key={p}>
                <td className="border-b p-1">{p}</td>
                <td className="border-b p-1 text-right tabular-nums">{nf(r.future[i])}</td>
                <td className="border-b p-1 text-right tabular-nums">{nf(r.future_low[i])}</td>
                <td className="border-b p-1 text-right tabular-nums">{nf(r.future_high[i])}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="mt-3 list-disc pl-6 text-gray-600">{r.notes.map((n) => <li key={n}>{n}</li>)}</ul>
    </div>
  );
}

function AnomalyCard({ r }: { r: AnomalyResult }) {
  const flagged = new Set(r.flagged_periods);
  const data = r.periods.map((p, i) => ({
    name: p, value: r.values[i], flag: flagged.has(p) ? r.values[i] : null,
  }));
  return (
    <div className="mt-4 rounded border border-gray-200 p-4 text-base text-gray-900">
      <p className="font-medium">{r.sentence}</p>
      {r.periods.length < 24 && (
        <p className="mt-1 text-gray-600">With under 2 years of data, seasonal peaks can look unusual.</p>
      )}
      <div className="mt-3 h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data}>
            <CartesianGrid strokeDasharray="3 3" stroke="#eef0f1" />
            <XAxis dataKey="name" tick={{ fontSize: 14 }} /><YAxis tick={{ fontSize: 14 }} /><Tooltip />
            <Bar dataKey="value" fill="#1f7a5c" name="value" />
            <Bar dataKey="flag" fill="#b45309" name="unusual" />
          </BarChart>
        </ResponsiveContainer>
      </div>
      {r.table.length > 0 && (
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-left text-base">
            <thead><tr>
              <th className="border-b p-1">period</th><th className="border-b p-1 text-right">value</th>
              <th className="border-b p-1 text-right">expected</th><th className="border-b p-1 text-right">% deviation</th>
            </tr></thead>
            <tbody>
              {r.table.map((t) => (
                <tr key={t.period}>
                  <td className="border-b p-1">{t.period}</td>
                  <td className="border-b p-1 text-right tabular-nums">{nf(t.value)}</td>
                  <td className="border-b p-1 text-right tabular-nums">{nf(t.expected)}</td>
                  <td className="border-b p-1 text-right tabular-nums">{t.pct_deviation}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ul className="mt-3 list-disc pl-6 text-gray-600">{r.notes.map((n) => <li key={n}>{n}</li>)}</ul>
    </div>
  );
}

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
              <th className="border-b p-1 text-right">actual</th>
              <th className="border-b p-1 text-right">predicted</th>
            </tr>
          </thead>
          <tbody>
            {result.samples.map((row, i) => (
              <tr key={i}>
                {cols.map((c) => <td key={c} className="border-b p-1">{String(row[c])}</td>)}
                <td className="border-b p-1 text-right tabular-nums">{String(row.actual)}</td>
                <td className="border-b p-1 text-right tabular-nums">{String(row.predicted)}</td>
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
  const [dateCol, setDateCol] = useState("");
  const [valueCol, setValueCol] = useState("");
  const [agg, setAgg] = useState("sum");
  const [period, setPeriod] = useState("month");
  const [forecastRes, setForecastRes] = useState<ForecastResult | null>(null);
  const [anomalyRes, setAnomalyRes] = useState<AnomalyResult | null>(null);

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
      setDateCol((c) => c || d.columns.find((x) => x.sql_type === "TIMESTAMP")?.name || "");
      setValueCol((c) => c || d.columns.find((x) => x.sql_type === "BIGINT" || x.sql_type === "DOUBLE")?.name || "");
    }).catch(() => setDataset(null));
    listExperiments(datasetId).then(setExperiments).catch(() => setExperiments([]));
  }, [datasetId]);

  const isSeries = SERIES_TASKS.has(task);
  const dateCols = (dataset?.columns ?? []).filter((c) => c.sql_type === "TIMESTAMP");
  const numCols = (dataset?.columns ?? []).filter((c) => c.sql_type === "BIGINT" || c.sql_type === "DOUBLE");

  async function runSeries(id: number) {
    setBusy(true); setError(""); setCurrent(null); setForecastRes(null); setAnomalyRes(null);
    try {
      const body = { date_column: dateCol, value_column: valueCol, aggregation: agg, period };
      if (task === "forecast") setForecastRes(await forecastMetric(id, body));
      else setAnomalyRes(await anomalyMetric(id, body));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function run() {
    if (datasetId == null) return;
    if (isSeries) return runSeries(datasetId);
    if (!target) return;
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
            className="min-h-11 max-w-[14rem] truncate rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent md:min-h-0"
          >
            {datasets.length === 0 && <option value="">No datasets</option>}
            {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        </label>
        <label>
          <span className="text-gray-600">Task</span>{" "}
          <select aria-label="Task" value={task} onChange={(e) => setTask(e.target.value)}
            className="min-h-11 rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent md:min-h-0">
            <option value="regression">predict a number</option>
            <option value="classification">predict a category</option>
            <option value="forecast">forecast a metric over time</option>
            <option value="anomaly">find unusual periods</option>
          </select>
        </label>
        {isSeries ? (
          <>
            <label><span className="text-gray-600">Date</span>{" "}
              <select aria-label="Date column" value={dateCol} onChange={(e) => setDateCol(e.target.value)}
                className="min-h-11 rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent md:min-h-0">
                {dateCols.length === 0 && <option value="">No confirmed date column</option>}
                {dateCols.map((c) => <option key={c.id} value={c.name}>{c.name}</option>)}
              </select></label>
            <label><span className="text-gray-600">Value</span>{" "}
              <select aria-label="Value column" value={valueCol} onChange={(e) => setValueCol(e.target.value)}
                className="min-h-11 rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent md:min-h-0">
                {numCols.length === 0 && <option value="">No confirmed number column</option>}
                {numCols.map((c) => <option key={c.id} value={c.name}>{c.name}</option>)}
              </select></label>
            <label><span className="text-gray-600">Aggregate</span>{" "}
              <select aria-label="Aggregation" value={agg} onChange={(e) => setAgg(e.target.value)}
                className="min-h-11 rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent md:min-h-0">
                <option value="sum">sum</option><option value="mean">mean</option><option value="count">count</option>
              </select></label>
            <label><span className="text-gray-600">Period</span>{" "}
              <select aria-label="Period" value={period} onChange={(e) => setPeriod(e.target.value)}
                className="min-h-11 rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent md:min-h-0">
                <option value="month">month</option><option value="week">week</option>
              </select></label>
          </>
        ) : (
          <label>
            <span className="text-gray-600">Target</span>{" "}
            <select aria-label="Target column" value={target} onChange={(e) => setTarget(e.target.value)}
              className="min-h-11 rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent md:min-h-0">
              {(dataset?.columns ?? []).map((c) => <option key={c.id} value={c.name}>{c.name}</option>)}
            </select>
          </label>
        )}
        <button type="button" onClick={run}
          disabled={busy || (isSeries ? (!dateCol || !valueCol) : !target)}
          className="rounded bg-accent px-4 py-2 text-white hover:bg-accent-hover focus:ring-2 focus:ring-accent disabled:opacity-50">
          {busy ? (isSeries ? "Analysing…" : "Training…") : isSeries ? "Run" : "Run prediction"}
        </button>
      </div>

      {error && <p role="alert" className="mt-3 text-red-700">{error}</p>}
      {task === "forecast" && forecastRes && <ForecastCard r={forecastRes} />}
      {task === "anomaly" && anomalyRes && <AnomalyCard r={anomalyRes} />}
      {!isSeries && current?.result && <ResultCard result={current.result} />}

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
