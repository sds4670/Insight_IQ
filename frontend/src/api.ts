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

export function uploadDataset(projectId: number, file: File): Promise<Dataset> {
  const form = new FormData();
  form.append("project_id", String(projectId));
  form.append("file", file);
  return fetch("/api/datasets/upload", { method: "POST", body: form }).then(j<Dataset>);
}

export interface ConfirmColumn {
  name: string;
  sql_type: string;
  unit: Unit;
  currency: string | null;
  description: string;
  date_format?: string | null;
}

export const confirmDataset = (id: number, columns: ConfirmColumn[]) =>
  fetch(`/api/datasets/${id}/confirm`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ columns }),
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

export const listExperiments = (datasetId: number) =>
  fetch(`/api/datasets/${datasetId}/experiments`).then(j<Experiment[]>);
