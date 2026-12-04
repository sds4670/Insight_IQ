import { useEffect, useState } from "react";
import {
  createMetric, deleteMetric, listDatasets, listMetrics, testRunMetric, updateMetric,
} from "../api";
import type { Dataset, Metric } from "../types";

type Form = { id: number | null; name: string; description: string; sql: string; currency: string };
const EMPTY: Form = { id: null, name: "", description: "", sql: "", currency: "" };

export default function Metrics({ projectId }: { projectId: number | null }) {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [datasetId, setDatasetId] = useState<number | null>(null);
  const [metrics, setMetrics] = useState<Metric[]>([]);
  const [form, setForm] = useState<Form>(EMPTY);
  const [error, setError] = useState("");
  const [result, setResult] = useState("");

  useEffect(() => {
    if (projectId == null) return;
    listDatasets(projectId)
      .then((ds) => {
        setDatasets(ds);
        setDatasetId((cur) => cur ?? ds[0]?.id ?? null);
      })
      .catch(() => setDatasets([]));
  }, [projectId]);

  useEffect(() => {
    if (datasetId != null) listMetrics(datasetId).then(setMetrics).catch(() => setMetrics([]));
  }, [datasetId]);

  async function refresh() {
    if (datasetId != null) setMetrics(await listMetrics(datasetId));
  }

  async function save() {
    setError("");
    setResult("");
    if (datasetId == null) return;
    const body = {
      name: form.name,
      description: form.description,
      sql: form.sql,
      currency: form.currency.trim() === "" ? null : form.currency.trim(),
    };
    try {
      if (form.id == null) await createMetric(datasetId, body);
      else await updateMetric(form.id, body);
      setForm(EMPTY);
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function remove(id: number) {
    setError("");
    setResult("");
    await deleteMetric(id);
    if (form.id === id) setForm(EMPTY);
    await refresh();
  }

  async function run(id: number) {
    setError("");
    setResult("");
    try {
      const out = await testRunMetric(id);
      setResult(`${out.columns.join(", ")} = ${out.rows.map((r) => r.join(" | ")).join("; ")}`);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <section className="mx-auto max-w-3xl">
      <h1 className="text-2xl font-semibold text-gray-900">Business definitions</h1>

      <label className="mt-3 block">
        <span className="text-gray-600">Dataset</span>
        <select
          aria-label="Dataset"
          value={datasetId ?? ""}
          onChange={(e) => setDatasetId(e.target.value ? Number(e.target.value) : null)}
          className="ml-2 rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent"
        >
          {datasets.length === 0 && <option value="">No datasets</option>}
          {datasets.map((d) => (
            <option key={d.id} value={d.id}>{d.name}</option>
          ))}
        </select>
      </label>

      <ul className="mt-4 space-y-2">
        {metrics.length === 0 && <li className="text-gray-600">No metrics yet.</li>}
        {metrics.map((m) => (
          <li key={m.id} className="rounded border border-gray-200 p-2">
            <div className="font-medium">
              {m.name}
              {m.currency ? ` (${m.currency})` : ""}
            </div>
            {m.description && <div className="text-sm text-gray-600">{m.description}</div>}
            <code className="block whitespace-pre-wrap break-words text-sm text-gray-700">{m.sql}</code>
            <div className="mt-1 flex gap-2">
              <button type="button" onClick={() => run(m.id)}
                className="rounded bg-accent px-2 py-1 text-sm text-white hover:bg-accent-hover focus:ring-2 focus:ring-accent">
                Test run
              </button>
              <button type="button"
                onClick={() => setForm({ id: m.id, name: m.name, description: m.description, sql: m.sql, currency: m.currency ?? "" })}
                className="rounded border border-gray-300 px-2 py-1 text-sm hover:bg-gray-100 focus:ring-2 focus:ring-accent">
                Edit
              </button>
              <button type="button" onClick={() => remove(m.id)}
                className="rounded border border-gray-300 px-2 py-1 text-sm hover:bg-gray-100 focus:ring-2 focus:ring-accent">
                Delete
              </button>
            </div>
          </li>
        ))}
      </ul>

      <form className="mt-5 space-y-2" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <h2 className="font-semibold">{form.id == null ? "New metric" : "Edit metric"}</h2>
        <div className="flex gap-2">
          <input aria-label="Metric name" placeholder="Name" value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            className="flex-1 rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent" />
          <input aria-label="Currency" placeholder="Currency (optional)" value={form.currency}
            onChange={(e) => setForm({ ...form, currency: e.target.value })}
            className="w-40 rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent" />
        </div>
        <input aria-label="Metric description" placeholder="Description" value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })}
          className="w-full rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent" />
        <textarea aria-label="Metric SQL" placeholder="SELECT ... FROM data" value={form.sql} rows={3}
          onChange={(e) => setForm({ ...form, sql: e.target.value })}
          className="w-full rounded border border-gray-300 p-1 font-mono text-sm focus:ring-2 focus:ring-accent" />
        <div className="flex gap-2">
          <button type="submit"
            className="rounded bg-accent px-3 py-1 text-white hover:bg-accent-hover focus:ring-2 focus:ring-accent">
            Save
          </button>
          <button type="button" onClick={() => { setForm(EMPTY); setError(""); setResult(""); }}
            className="rounded border border-gray-300 px-3 py-1 hover:bg-gray-100 focus:ring-2 focus:ring-accent">
            Clear
          </button>
        </div>
      </form>

      {error && <p role="alert" className="mt-3 text-red-700">{error}</p>}
      {result && <p className="mt-3 text-gray-800">Result: {result}</p>}
    </section>
  );
}
