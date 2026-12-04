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
  // C1: category-value sharing (names only).
  share_values?: boolean;
  values_eligible?: boolean;
  category_values?: string[];
}

export interface Dataset {
  id: number;
  project_id?: number;
  name: string;
  row_count: number;
  confirmed: boolean;
  column_count?: number;
  created_at?: string;
  share_category_values?: boolean;
  import_summary?: string;
  columns: Column[];
}

export interface Preview {
  columns: string[];
  rows: unknown[][];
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
  explain?: string[];
  next_questions?: string[];
  cached?: boolean;
  matched_metric?: string | null;
  versions: { prompt: string; workflow: string };
}

// Charts & dashboard (P4)
export interface ChartSummary {
  id: number;
  dataset_id: number;
  project_id: number;
  title: string;
  question: string;
  created_at: string;
}

export interface OpenedChart {
  id: number;
  dataset_id: number;
  pinned: boolean;
  title: string;
  question: string;
  sql: string;
  sentence?: string;
  refused?: string;
  chart?: ChartSpec;
  currency?: string | null;
  explanation: string;
  metric_name: string | null;
  metric_description: string | null;
  data_changed: boolean;
  saved_hash: string;
  current_hash: string;
  prompt_version: string;
  workflow_version: string;
}

export interface DashboardView {
  project_id: number;
  items: { chart_id: number; title: string; question: string; position: number }[];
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

export interface ForecastResult {
  periods: string[];
  values: number[];
  future_periods: string[];
  future: number[];
  future_low: number[];
  future_high: number[];
  baseline_mae: number;
  ridge_mae: number;
  improvement: number;
  verdict: string;
  interval: number;
  holdout: number;
  dropped_partial: boolean;
  sentence: string;
  notes: string[];
}

export interface AnomalyResult {
  periods: string[];
  values: number[];
  flagged_periods: string[];
  table: { period: string; value: number; expected: number; pct_deviation: number }[];
  dropped_partial: boolean;
  sentence: string;
  notes: string[];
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
