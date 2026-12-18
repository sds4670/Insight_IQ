import { useEffect, useState } from "react";
import {
  createMetric, deleteMetric, listDatasets, listMetrics, testRunMetric, updateMetric,
} from "../api";
import type { Dataset, Metric } from "../types";
import PageHeader from "./PageHeader";
import { Button, Card, EmptyState, SidePanel, useToast } from "./ui";

type Form = { id: number | null; name: string; description: string; sql: string; currency: string };
const EMPTY: Form = { id: null, name: "", description: "", sql: "", currency: "" };

export default function Metrics({ projectId }: { projectId: number | null }) {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [datasetId, setDatasetId] = useState<number | null>(null);
  const [metrics, setMetrics] = useState<Metric[]>([]);
  const [form, setForm] = useState<Form>(EMPTY);
  const [panelOpen, setPanelOpen] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState("");
  const toast = useToast();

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

  function openNew() {
    setForm(EMPTY); setError(""); setResult(""); setPanelOpen(true);
  }

  function openEdit(m: Metric) {
    setForm({ id: m.id, name: m.name, description: m.description, sql: m.sql, currency: m.currency ?? "" });
    setError(""); setResult(""); setPanelOpen(true);
  }

  async function save() {
    setError("");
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
      setPanelOpen(false);
      setForm(EMPTY);
      await refresh();
      toast("success", "Definition saved.");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function remove(id: number) {
    setError(""); setResult("");
    await deleteMetric(id);
    if (form.id === id) setForm(EMPTY);
    await refresh();
    toast("success", "Definition deleted.");
  }

  async function run(id: number) {
    setError(""); setResult("");
    try {
      const out = await testRunMetric(id);
      setResult(`${out.columns.join(", ")} = ${out.rows.map((r) => r.join(" | ")).join("; ")}`);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <section className="mx-auto max-w-3xl">
      <PageHeader title="Business definitions"
        subtitle="Plain-English names for the numbers your team cares about."
        actions={<Button onClick={openNew} disabled={datasetId == null}>+ New definition</Button>} />

      <label className="mt-4 block">
        <span className="text-body text-ink-secondary">Dataset</span>
        <select
          aria-label="Dataset"
          value={datasetId ?? ""}
          onChange={(e) => setDatasetId(e.target.value ? Number(e.target.value) : null)}
          className="ml-2 min-h-[44px] rounded-control border border-hairline p-1 text-body text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent md:min-h-[40px]"
        >
          {datasets.length === 0 && <option value="">No datasets</option>}
          {datasets.map((d) => (
            <option key={d.id} value={d.id}>{d.name}</option>
          ))}
        </select>
      </label>

      {metrics.length === 0 ? (
        <div className="mt-4">
          <EmptyState icon="definitions" title="No business definitions yet for this dataset."
            action={<Button onClick={openNew} disabled={datasetId == null}>+ New definition</Button>} />
        </div>
      ) : (
        <ul className="mt-4 grid gap-3 sm:grid-cols-2">
          {metrics.map((m) => (
            <li key={m.id}>
              <Card className="flex h-full flex-col">
                <div className="flex items-start justify-between gap-2">
                  <p className="font-medium text-ink-primary">
                    {m.name}{m.currency ? ` (${m.currency})` : ""}
                  </p>
                </div>
                {m.description ? (
                  <p className="mt-1 flex-1 text-body text-ink-secondary">{m.description}</p>
                ) : (
                  <p className="mt-1 flex-1 text-body text-ink-secondary">No description yet.</p>
                )}
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button variant="secondary" onClick={() => run(m.id)}>Test run</Button>
                  <Button variant="ghost" onClick={() => openEdit(m)}>Edit</Button>
                  <Button variant="danger" onClick={() => remove(m.id)}>Delete</Button>
                </div>
              </Card>
            </li>
          ))}
        </ul>
      )}

      {result && <p className="mt-3 text-body text-ink-primary">Result: {result}</p>}

      <SidePanel open={panelOpen} onClose={() => setPanelOpen(false)}
        title={form.id == null ? "New definition" : "Edit definition"}>
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
          <label className="block">
            <span className="text-body text-ink-secondary">Name</span>
            <input aria-label="Metric name" placeholder="e.g. Net revenue" value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="mt-1 min-h-[44px] w-full rounded-control border border-hairline p-2 text-body text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent md:min-h-[40px]" />
          </label>
          <label className="block">
            <span className="text-body text-ink-secondary">Currency (optional)</span>
            <input aria-label="Currency" placeholder="e.g. GBP" value={form.currency}
              onChange={(e) => setForm({ ...form, currency: e.target.value })}
              className="mt-1 min-h-[44px] w-full rounded-control border border-hairline p-2 text-body text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent md:min-h-[40px]" />
          </label>
          <label className="block">
            <span className="text-body text-ink-secondary">Description</span>
            <input aria-label="Metric description" placeholder="Plain-English description" value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              className="mt-1 min-h-[44px] w-full rounded-control border border-hairline p-2 text-body text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent md:min-h-[40px]" />
          </label>
          <label className="block">
            <span className="text-body text-ink-secondary">SQL</span>
            <textarea aria-label="Metric SQL" placeholder="SELECT ... FROM data" value={form.sql} rows={4}
              onChange={(e) => setForm({ ...form, sql: e.target.value })}
              className="mt-1 w-full rounded-control border border-hairline p-2 font-mono text-body text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent" />
          </label>
          {error && <p role="alert" className="text-body text-red-700">{error}</p>}
          <div className="flex gap-2">
            <Button type="submit">Save</Button>
            <Button type="button" variant="ghost" onClick={() => setPanelOpen(false)}>Cancel</Button>
          </div>
        </form>
      </SidePanel>
    </section>
  );
}
