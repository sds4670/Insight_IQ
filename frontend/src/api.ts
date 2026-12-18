import type {
  AnswerResponse, Dataset, Experiment, Metric, Project, ThreadTurn, Unit,
} from "./types";

export class ApiError extends Error {
  status?: number;
  constructor(message: string, status?: number) {
    super(message);
    this.status = status;
  }
}

async function j<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw new ApiError(body.detail || "Request failed", resp.status);
  }
  return resp.json() as Promise<T>;
}

// POLISH-2: a failed request's raw text (e.g. a 404's "Not Found") is never shown as-is.
// 400/422 messages are already plain English from the backend and pass through unchanged;
// a 404 or a network failure (fetch rejected before any response existed) both mean the
// same thing to an owner -- something in the app isn't reachable -- and 5xx is the
// server's own fault, not something retyping the question fixes.
const NOT_REACHABLE = "Couldn't reach that part of the app. Restart the app and try again.";
const SERVER_ERROR = "Something went wrong on our side. Try again.";

export function friendlyError(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 404) return NOT_REACHABLE;
    if (e.status != null && e.status >= 500) return SERVER_ERROR;
    return e.message || NOT_REACHABLE;
  }
  return NOT_REACHABLE;
}

export const listProjects = () => fetch("/api/projects").then(j<Project[]>);

export const createProject = (name: string) =>
  fetch("/api/projects", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  }).then(j<Project>);

// CURRENCY-1: an optional, per-project display currency. `currency: null` resets every
// value back to its own confirmed currency.
export const setProjectCurrency = (projectId: number, currency: string | null) =>
  fetch(`/api/projects/${projectId}/currency`, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ currency }),
  }).then(j<Project>);

// Cheap client-side gate (no currency word -> never asks the backend) before the
// backend's own keyword+LLM check; a plain {currency: null} either way is a no-op.
export const parseCurrencyRequest = (projectId: number, text: string) =>
  fetch(`/api/projects/${projectId}/currency/parse`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  }).then(j<{ currency: string | null }>);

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

// Data check (DQ-1; 0 provider calls)
import type { CheckResult } from "./types";
export const runCheck = (datasetId: number, force = false) =>
  fetch(`/api/datasets/${datasetId}/check${force ? "?force=true" : ""}`, { method: "POST" })
    .then(j<CheckResult>);
export const getCheckExamples = (datasetId: number, column: string, kind: string) =>
  fetch(`/api/datasets/${datasetId}/check/examples?column=${encodeURIComponent(column)}&kind=${encodeURIComponent(kind)}`)
    .then(j<{ rows: { row_number: number; value: unknown }[] }>);

// Dataset edit operations (DQ-2; 0 provider calls)
import type { EditLogRow, EditPreviewResult } from "./types";
export interface EditBody {
  op: string; column?: string | null; new_name?: string | null; find?: string | null;
  replace_to?: string | null; case_sensitive?: boolean; fill_value?: string | null;
}
async function editCall<T>(url: string, body: EditBody): Promise<T> {
  const resp = await fetch(url, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  return j<T>(resp);
}
export const editPreview = (datasetId: number, body: EditBody) =>
  editCall<EditPreviewResult>(`/api/datasets/${datasetId}/edit/preview`, body);
export const editApply = (datasetId: number, body: EditBody) =>
  editCall<EditPreviewResult & { dataset: Dataset }>(`/api/datasets/${datasetId}/edit/apply`, body);
export const getEditLog = (datasetId: number) =>
  fetch(`/api/datasets/${datasetId}/edit/log`).then(j<EditLogRow[]>);
export const resetToOriginal = (datasetId: number) =>
  fetch(`/api/datasets/${datasetId}/edit/reset`, { method: "POST" }).then(j<Dataset>);

// Auto-dashboard (AUTO-DASH-1; 0 provider calls)
import type { AutoDashProposeResult } from "./types";
export const proposeDashboard = (datasetId: number) =>
  fetch(`/api/datasets/${datasetId}/dashboard/propose`, { method: "POST" })
    .then(j<AutoDashProposeResult>);
export const createAutoDashboard = (
  datasetId: number, tiles: { spec: Record<string, unknown>; title: string }[],
) =>
  fetch(`/api/datasets/${datasetId}/dashboard/create`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tiles }),
  }).then(j<{ created_chart_ids: number[] }>);

// INTERACT-1: "What changed" for an unsaved propose() tile, or for an already-pinned item.
import type { ExplainResult } from "./types";
export const explainTile = (datasetId: number, spec: Record<string, unknown>) =>
  fetch(`/api/datasets/${datasetId}/dashboard/explain`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ spec }),
  }).then(j<ExplainResult>);
export const explainDashboardItem = (itemId: number) =>
  fetch(`/api/dashboard/items/${itemId}/explain`, { method: "POST" }).then(j<ExplainResult>);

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

export const filterDashboard = (projectId: number, filters: import("./types").DashboardFilter[]) =>
  fetch(`/api/projects/${projectId}/dashboard/filter`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ filters }),
  }).then(j<DashboardView>);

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
