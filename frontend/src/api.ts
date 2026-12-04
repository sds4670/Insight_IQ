import type {
  AnswerResponse, Dataset, Experiment, Metric, Project, ThreadTurn, Unit,
} from "./types";

async function j<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw new Error(body.detail || "Request failed");
  }
  return resp.json() as Promise<T>;
}

export const listProjects = () => fetch("/api/projects").then(j<Project[]>);

export const listDatasets = (projectId: number) =>
  fetch(`/api/datasets?project_id=${projectId}`).then(j<Dataset[]>);

export const getDataset = (id: number) => fetch(`/api/datasets/${id}`).then(j<Dataset>);

export const previewDataset = (id: number, limit = 10) =>
  fetch(`/api/datasets/${id}/preview?limit=${limit}`).then(j<import("./types").Preview>);

export interface SheetChoice {
  needs_sheet: true;
  sheets: { name: string; rows: number; cols: number }[];
}

// XLSX-1: a .xlsx with more than one visible sheet returns 409 with the sheet list; the
// caller shows a picker and re-uploads the same file with `sheet`.
export async function uploadDataset(
  projectId: number, file: File, sheet?: string,
): Promise<Dataset | SheetChoice> {
  const form = new FormData();
  form.append("project_id", String(projectId));
  form.append("file", file);
  if (sheet) form.append("sheet", sheet);
  const resp = await fetch("/api/datasets/upload", { method: "POST", body: form });
  if (resp.status === 409) return (await resp.json()).detail as SheetChoice;
  return j<Dataset>(resp);
}

export interface ConfirmColumn {
  name: string;
  sql_type: string;
  unit: Unit;
  currency: string | null;
  description: string;
  date_format?: string | null;
  share_values?: boolean;
}

export const confirmDataset = (
  id: number,
  columns: ConfirmColumn[],
  shareCategoryValues = false,
) =>
  fetch(`/api/datasets/${id}/confirm`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ columns, share_category_values: shareCategoryValues }),
  }).then(j<Dataset>);

export const editColumn = (
  id: number,
  body: { description?: string; unit?: Unit; currency?: string | null },
) =>
  fetch(`/api/columns/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then(j);

export interface MetricBody {
  name: string;
  description: string;
  sql: string;
  currency: string | null;
}

export const listMetrics = (datasetId: number) =>
  fetch(`/api/datasets/${datasetId}/metrics`).then(j<Metric[]>);

export const createMetric = (datasetId: number, body: MetricBody) =>
  fetch(`/api/datasets/${datasetId}/metrics`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then(j<Metric>);

export const updateMetric = (id: number, body: MetricBody) =>
  fetch(`/api/metrics/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then(j<Metric>);

export const deleteMetric = (id: number) =>
  fetch(`/api/metrics/${id}`, { method: "DELETE" }).then(j);

export interface TestRunResult {
  columns: string[];
  rows: unknown[][];
}

export const testRunMetric = (id: number) =>
  fetch(`/api/metrics/${id}/test-run`, { method: "POST" }).then(j<TestRunResult>);

// ASK-UX-1: deterministic suggested questions for a dataset (server-computed, no AI).
export const getSuggestions = (datasetId: number) =>
  fetch(`/api/datasets/${datasetId}/suggestions`)
    .then(j<{ suggestions: string[] }>)
    .then((r) => r.suggestions);

export const ask = (
  datasetId: number,
  question: string,
  opts?: { thread?: ThreadTurn[]; clarificationChoice?: string | null },
) =>
  fetch("/api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      dataset_id: datasetId,
      question,
      thread: opts?.thread ?? [],
      clarification_choice: opts?.clarificationChoice ?? null,
    }),
  }).then(j<AnswerResponse>);

// Predictions (P5a)
export const startPrediction = (
  datasetId: number,
  body: { task: string; target: string; features: string[] | null },
) =>
  fetch(`/api/datasets/${datasetId}/predict`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then(j<{ experiment_id: number; status: string }>);

export const getExperiment = (id: number) =>
  fetch(`/api/experiments/${id}`).then(j<Experiment>);

// Forecast + anomaly (EXT-1; 0 provider calls)
export interface SeriesBody {
  date_column: string; value_column: string; aggregation: string; period?: string;
}
import type { ForecastResult, AnomalyResult } from "./types";
export const forecastMetric = (datasetId: number, body: SeriesBody) =>
  fetch(`/api/datasets/${datasetId}/forecast`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  }).then(j<ForecastResult>);
export const anomalyMetric = (datasetId: number, body: SeriesBody) =>
  fetch(`/api/datasets/${datasetId}/anomaly`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  }).then(j<AnomalyResult>);

export const listExperiments = (datasetId: number) =>
  fetch(`/api/datasets/${datasetId}/experiments`).then(j<Experiment[]>);

// Charts & dashboard (P4)
import type { ChartSpec, ChartSummary, OpenedChart, DashboardView } from "./types";

export const saveChart = (body: {
  dataset_id: number; title: string; question: string; sql: string;
  chart_spec: ChartSpec; matched_metric: string | null; explanation: string;
  currency: string | null; prompt_version: string; workflow_version: string;
}) =>
  fetch("/api/charts", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then(j<ChartSummary>);

export const listCharts = (projectId: number) =>
  fetch(`/api/charts?project_id=${projectId}`).then(j<ChartSummary[]>);

export const openChart = (id: number) => fetch(`/api/charts/${id}`).then(j<OpenedChart>);

export const renameChart = (id: number, title: string) =>
  fetch(`/api/charts/${id}`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  }).then(j<ChartSummary>);

export const deleteChart = (id: number) =>
  fetch(`/api/charts/${id}`, { method: "DELETE" }).then(j);

export const getDashboard = (projectId: number) =>
  fetch(`/api/projects/${projectId}/dashboard`).then(j<DashboardView>);

export const pinChart = (projectId: number, chartId: number) =>
  fetch("/api/dashboard/pin", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project_id: projectId, chart_id: chartId }),
  }).then(j);

export const unpinChart = (projectId: number, chartId: number) =>
  fetch("/api/dashboard/unpin", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project_id: projectId, chart_id: chartId }),
  }).then(j);

export async function downloadPdf(url: string, filename: string): Promise<void> {
  const resp = await fetch(url);
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw new Error(body.detail || "Could not export PDF");
  }
  const blob = await resp.blob();
  const href = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = href;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(href);
}
