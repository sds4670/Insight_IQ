export type Unit = "money" | "percent" | "count" | "none";

export interface Column {
  id: number;
  name: string;
  ordinal: number;
  sql_type: string;
  raw_type: string;
  missing_count: number;
  failed_count: number;
  description: string;
  unit: Unit;
  currency: string | null;
  suggested_unit: Unit;
  suggested_currency: string | null;
  is_date_like: boolean;
  detected_date_format: string | null;
  date_format: string | null;
  confirmed: boolean;
}

export interface Dataset {
  id: number;
  project_id?: number;
  name: string;
  row_count: number;
  confirmed: boolean;
  columns: Column[];
}

export interface Project {
  id: number;
  name: string;
  is_default: boolean;
}

export interface Metric {
  id: number;
  dataset_id: number;
  name: string;
  description: string;
  sql: string;
  currency: string | null;
}

export interface ChartSpec {
  type: "bar" | "line" | "stat" | "none";
  data?: { name: string; value: number }[];
  x?: string;
  y?: string;
  label?: string;
  value?: number | string;
  display?: string;
}

export interface AnswerResponse {
  sentence: string;
  chart: ChartSpec;
  sql: string | null;
  explanation: string;
  currency: string | null;
  clarification: string | null;
  choices?: string[] | null;
  cached?: boolean;
  versions: { prompt: string; workflow: string };
}

export interface ThreadTurn {
  question: string;
  sql: string | null;
}

export interface Driver {
  feature: string;
  label: string;
  importance: number;
}

export interface PredictionResult {
  task: string;
  target: string;
  features: string[];
  verdict: string;
  verdict_reasons: string[];
  improvement_pct: number;
  typical_miss:
    | { value: number; unit: string | null; currency: string | null; pct_of_median: number | null }
    | null;
  selected_model: string;
  baseline: string;
  metrics: Record<string, number | null>;
  drivers: Driver[];
  cautions: string[];
  samples: Record<string, unknown>[];
  split: { train: number; val: number; test: number };
}

export interface Experiment {
  id: number;
  dataset_id: number;
  task: string;
  target: string;
  features: string[];
  status: string;
  verdict: string | null;
  error: string | null;
  created_at: string;
  result?: PredictionResult;
}
