import { useEffect, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import {
  anomalyMetric, forecastMetric, friendlyError, getDataset, getExperiment, listDatasets,
  listExperiments, startPrediction,
} from "../api";
import type { AnomalyResult, Dataset, Experiment, ForecastResult, PredictionResult } from "../types";
import PageHeader from "./PageHeader";
import { Button, Card } from "./ui";

const SERIES_TASKS = new Set(["forecast", "anomaly"]);
const nf = (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 2 });
// A raw column name (e.g. "units_bought") as a plain-English table header.
const humanize = (s: string) => {
  const t = s.replace(/_/g, " ").trim();
  return t ? t[0].toUpperCase() + t.slice(1) : s;
};

/** The ONE place Yes/Weakly/No turns into a headline -- unit-tested per branch. Reused by
 * both the number-prediction and category-prediction cards. */
export function verdictHeadline(verdict: string): string {
  if (verdict === "Yes") return "Yes, this can be predicted fairly well.";
  if (verdict === "Weakly") return "A little.";
  return "No.";
}

/** The second plain sentence + the one caution line, by verdict. Generic (not specific to
 * number vs category), so both cards share it. */
export function verdictBody(verdict: string): { extra: string | null; caution: string | null } {
  if (verdict === "Weakly") {
    return { extra: "Better than guessing, but not by much.", caution: "Don't rely on it for big decisions." };
  }
  if (verdict === "No") {
    return { extra: "This data can't predict this better than a simple guess.", caution: null };
  }
  return { extra: null, caution: null };
}

/** One plain caution line from the model's own cautions (jargon removed, never more than
 * one shown). Column names come straight from the existing caution text, not recomputed. */
function plainCaution(cautions: string[]): string | null {
  for (const c of cautions) {
    const dup = c.match(/Column '([^']+)' duplicates the target/);
    if (dup) return `Warning: column "${dup[1]}" almost gives away the answer, so this may look better than it will in real life.`;
    const idLike = c.match(/ID-like column\(s\) in the features \(([^)]+)\)/);
    if (idLike) {
      const col = idLike[1].split(",")[0].trim();
      return `Warning: column "${col}" almost gives away the answer, so this may look better than it will in real life.`;
    }
    if (/can reproduce the target/.test(c)) {
      return "Warning: something in this data almost gives away the answer, so this may look better than it will in real life.";
    }
  }
  return cautions[0] ?? null;
}

function ForecastCard({ r }: { r: ForecastResult }) {
  const data = [
    ...r.periods.map((p, i) => ({ name: p, value: r.values[i] })),
    ...r.future_periods.map((p, i) => ({ name: p, forecast: r.future[i] })),
  ];
  const n = r.future_periods.length;
  const sentence = r.verdict === "Yes"
    ? "This assumes the past pattern continues, so treat it as a rough guide."
    : "Our method was not clearly better than repeating last year, so treat this loosely.";
  return (
    <div className="mt-4 rounded-card border border-hairline bg-surface-card p-6 text-body text-ink-primary shadow-subtle">
      <p className="text-card-title font-semibold">
        Next {n} periods: about {nf(r.future[0])} (likely between {nf(r.future_low[0])} and {nf(r.future_high[0])}).
      </p>
      <p className="mt-2 text-gray-800">{sentence}</p>
      {r.dropped_partial && (
        <p className="mt-1 text-gray-600">The most recent period was still in progress, so it was left out.</p>
      )}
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
            <th className="border-b p-1">period</th><th className="border-b p-1 text-right">expected</th>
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
      <details className="mt-3">
        <summary className="min-h-[44px] flex items-center cursor-pointer text-accent md:min-h-0">How we checked</summary>
        <p className="mt-1 text-gray-600">
          Compared against simply repeating the same period last year: our average error was{" "}
          {nf(r.ridge_mae)}, versus {nf(r.baseline_mae)} for that simple comparison
          ({Math.round(r.improvement * 100)}% better). The shaded/low-high range is an
          approximate 80% interval, not a guarantee. Based on {r.periods.length} past periods,
          with the last {r.holdout} held back to check the method before trusting it.
        </p>
      </details>
    </div>
  );
}

function AnomalyCard({ r }: { r: AnomalyResult }) {
  const flagged = new Set(r.flagged_periods);
  const data = r.periods.map((p, i) => ({
    name: p, value: r.values[i], flag: flagged.has(p) ? r.values[i] : null,
  }));
  const k = r.flagged_periods.length;
  return (
    <div className="mt-4 rounded-card border border-hairline bg-surface-card p-6 text-body text-ink-primary shadow-subtle">
      <p className="text-card-title font-semibold">
        {k} period{k === 1 ? "" : "s"} look unusual compared with the periods around them.
      </p>
      {r.periods.length < 24 && (
        <p className="mt-1 text-gray-600">With under 2 years of data, seasonal peaks can look unusual.</p>
      )}
      {r.dropped_partial && (
        <p className="mt-1 text-gray-600">The most recent period was still in progress, so it was left out.</p>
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
              <th className="border-b p-1 text-right">what we'd expect</th><th className="border-b p-1 text-right">% difference</th>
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
    </div>
  );
}

function ResultCard({ result }: { result: PredictionResult }) {
  const tm = result.typical_miss;
  const sym: Record<string, string> = { GBP: "£", USD: "$", EUR: "€" };
  const money = (v: number) => {
    const n = v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    return tm?.currency ? `${sym[tm.currency] ?? tm.currency + " "}${n}` : n;
  };
  // Sample rows come straight from the model (actual/predicted are raw floats, e.g.
  // 135858.99084999994) -- round for display only, never for the numbers used above.
  const fmtCell = (v: unknown) => (typeof v === "number" ? nf(v) : String(v));
  const headline = verdictHeadline(result.verdict);
  const { extra, caution: verdictCaution } = verdictBody(result.verdict);
  const isCategory = result.task === "classification";
  const pct = result.metrics.test_accuracy != null ? Math.round(result.metrics.test_accuracy * 100) : null;
  const majorityPct = result.metrics.majority_accuracy != null ? Math.round(result.metrics.majority_accuracy * 100) : null;
  const baselineErr = result.metrics.baseline_test_err;
  const caution = verdictCaution ?? plainCaution(result.cautions);
  const cols = result.features;

  return (
    <div className="mt-4 rounded-card border border-hairline bg-surface-card p-6 text-body text-ink-primary shadow-subtle">
      <p className="text-card-title font-semibold">{headline}</p>
      {isCategory ? (
        pct != null && majorityPct != null && (
          <p className="mt-2 text-gray-800">
            We picked the right answer {pct}% of the time on rows we hadn't seen. Always
            picking the most common answer would be right {majorityPct}% of the time.
          </p>
        )
      ) : (
        tm && baselineErr != null && (
          <p className="mt-2 text-gray-800">
            Our guesses were off by about {money(tm.value)} on average. Just guessing the
            average would be off by about {money(baselineErr)}.
          </p>
        )
      )}
      {extra && <p className="mt-1 text-gray-800">{extra}</p>}
      {caution && <p className="mt-2 text-amber-800">{caution}</p>}

      <h2 className="mt-4 font-semibold">What matters most</h2>
      <ol className="mt-1 list-decimal pl-6">
        {result.drivers.map((d) => (
          <li key={d.feature}>{d.label}</li>
        ))}
      </ol>

      <h2 className="mt-4 font-semibold">Sample rows (actual vs predicted)</h2>
      <div className="overflow-x-auto">
        <table className="mt-1 w-full text-left text-base">
          <thead>
            <tr>
              {cols.map((c) => <th key={c} className="border-b p-1">{humanize(c)}</th>)}
              <th className="border-b p-1 text-right">Actual</th>
              <th className="border-b p-1 text-right">Predicted</th>
            </tr>
          </thead>
          <tbody>
            {result.samples.map((row, i) => (
              <tr key={i}>
                {cols.map((c) => <td key={c} className="border-b p-1">{fmtCell(row[c])}</td>)}
                <td className="border-b p-1 text-right tabular-nums">{fmtCell(row.actual)}</td>
                <td className="border-b p-1 text-right tabular-nums">{fmtCell(row.predicted)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <details className="mt-4">
        <summary className="min-h-[44px] flex items-center cursor-pointer text-accent md:min-h-0">How we checked</summary>
        <p className="mt-1 text-base text-gray-600">
          Model: {result.selected_model} · compared against: {result.baseline} · rows used to
          train/tune/test: {result.split.train}/{result.split.val}/{result.split.test}
        </p>
        <p className="mt-1 text-base text-gray-600">Association, not cause.</p>
        <pre className="mt-2 overflow-x-auto rounded bg-gray-50 p-2 text-base">
          {JSON.stringify(result.metrics, null, 2)}
        </pre>
        <a
          className="mt-2 inline-flex min-h-[44px] items-center text-accent underline md:min-h-0"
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
      .then((ds) => {
        setDatasets(ds);
        // Prefer a confirmed dataset by default -- predicting needs the typed `data`
        // view confirming creates, so defaulting to an unconfirmed one (e.g. the most
        // recently uploaded) would just land on a disabled Run button.
        setDatasetId((c) => c ?? ds.find((d) => d.confirmed)?.id ?? ds[0]?.id ?? null);
      })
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
      setError(friendlyError(e));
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
      setError(friendlyError(e));
    } finally {
      setBusy(false);
    }
  }

  async function reopen(id: number) {
    setError("");
    setCurrent(await getExperiment(id));   // reads the saved card; no retraining
  }

  const selectCls = "min-h-[44px] rounded-control border border-hairline p-2 text-body text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent md:min-h-[40px]";

  return (
    <section className="max-w-3xl text-base">
      <PageHeader title="Predictions"
        subtitle="Train simple models to see whether a column can be predicted from the others." />

      <Card className="mt-4">
        <h2 className="text-card-title font-semibold text-ink-primary">1. What do you want to predict?</h2>
        <label className="mt-2 block">
          <span className="text-body text-ink-secondary">Task</span>{" "}
          <select aria-label="Task" value={task} onChange={(e) => setTask(e.target.value)} className={selectCls}>
            <option value="regression">predict a number</option>
            <option value="classification">predict a category</option>
            <option value="forecast">forecast a metric over time</option>
            <option value="anomaly">find unusual periods</option>
          </select>
        </label>
      </Card>

      <Card className="mt-4">
        <h2 className="text-card-title font-semibold text-ink-primary">2. Pick the data</h2>
        <div className="mt-2 flex flex-wrap items-end gap-3">
          <label>
            <span className="block text-body text-ink-secondary">Dataset</span>
            <select
              aria-label="Dataset" value={datasetId ?? ""}
              onChange={(e) => { setDatasetId(e.target.value ? Number(e.target.value) : null); setTarget(""); }}
              className={`${selectCls} max-w-[14rem] truncate`}
            >
              {datasets.length === 0 && <option value="">No datasets</option>}
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>{d.name}{d.confirmed ? "" : " (needs confirming)"}</option>
              ))}
            </select>
          </label>
          {isSeries ? (
            <>
              <label><span className="block text-body text-ink-secondary">Date</span>
                <select aria-label="Date column" value={dateCol} onChange={(e) => setDateCol(e.target.value)} className={selectCls}>
                  {dateCols.length === 0 && <option value="">No confirmed date column</option>}
                  {dateCols.map((c) => <option key={c.id} value={c.name}>{c.name}</option>)}
                </select></label>
              <label><span className="block text-body text-ink-secondary">Value</span>
                <select aria-label="Value column" value={valueCol} onChange={(e) => setValueCol(e.target.value)} className={selectCls}>
                  {numCols.length === 0 && <option value="">No confirmed number column</option>}
                  {numCols.map((c) => <option key={c.id} value={c.name}>{c.name}</option>)}
                </select></label>
              <label><span className="block text-body text-ink-secondary">Aggregate</span>
                <select aria-label="Aggregation" value={agg} onChange={(e) => setAgg(e.target.value)} className={selectCls}>
                  <option value="sum">sum</option><option value="mean">mean</option><option value="count">count</option>
                </select></label>
              <label><span className="block text-body text-ink-secondary">Period</span>
                <select aria-label="Period" value={period} onChange={(e) => setPeriod(e.target.value)} className={selectCls}>
                  <option value="month">month</option><option value="week">week</option>
                </select></label>
            </>
          ) : (
            <label>
              <span className="block text-body text-ink-secondary">Target</span>
              <select aria-label="Target column" value={target} onChange={(e) => setTarget(e.target.value)} className={selectCls}>
                {(dataset?.columns ?? []).map((c) => <option key={c.id} value={c.name}>{c.name}</option>)}
              </select>
            </label>
          )}
          <Button onClick={run}
            disabled={busy || dataset?.confirmed === false || (isSeries ? (!dateCol || !valueCol) : !target)}>
            {busy ? (isSeries ? "Analysing…" : "Training…") : isSeries ? "Run" : "Run prediction"}
          </Button>
        </div>
        {dataset?.confirmed === false && (
          <p className="mt-2 text-body text-ink-secondary">
            Confirm this dataset's column types on the Datasets page before predicting.
          </p>
        )}
      </Card>

      {error && <p role="alert" className="mt-3 text-body text-red-700">{error}</p>}

      <h2 className="mt-4 text-card-title font-semibold text-ink-primary">3. Result</h2>
      {task === "forecast" && forecastRes && <ForecastCard r={forecastRes} />}
      {task === "anomaly" && anomalyRes && <AnomalyCard r={anomalyRes} />}
      {!isSeries && current?.result && <ResultCard result={current.result} />}
      {!((task === "forecast" && forecastRes) || (task === "anomaly" && anomalyRes) || (!isSeries && current?.result)) && (
        <p className="mt-2 text-body text-ink-secondary">Run a prediction above to see the result here.</p>
      )}

      {experiments.length > 0 && (
        <div className="mt-6">
          <h2 className="font-semibold text-ink-primary">Saved experiments</h2>
          <ul className="mt-2 space-y-1">
            {experiments.map((e) => (
              <li key={e.id} className="flex min-w-0 items-center gap-3">
                <button type="button" onClick={() => reopen(e.id)}
                  className="min-h-[44px] min-w-0 truncate text-accent underline disabled:opacity-50 md:min-h-0"
                  disabled={e.status !== "done"}>
                  #{e.id} {e.task} → {e.target}
                </button>
                <span className="shrink-0 text-base text-ink-secondary">{e.status}{e.verdict ? ` · ${e.verdict}` : ""}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
