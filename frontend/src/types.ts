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

export interface CheckFinding {
  severity: "high" | "medium" | "low";
  kind: string;
  column: string | null;
  count: number;
  message: string;
}

export interface CheckResult {
  row_count: number;
  column_count: number;
  duplicate_rows: number;
  date_ranges: { column: string; min: string; max: string }[];
  findings: CheckFinding[];
  truncated: boolean;
  seconds: number;
  cached: boolean;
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
  check_result?: CheckResult | null;
  has_edits?: boolean;
  columns: Column[];
}

export interface EditPreviewResult {
  rows_affected: number;
  columns_affected: number;
}

export interface EditLogRow {
  id: number;
  op: string;
  column: string | null;
  affected_count: number;
  created_at: string;
}

export interface AutoDashTile {
  title: string;
  question: string;
  sql: string;
  chart: ChartSpec;
  sentence: string;
  currency: string | null;
  subtitle: string | null;
  spec: Record<string, unknown>;
  badge?: ChangeBadge | null;
}

export interface AutoDashProposeResult {
  tiles: AutoDashTile[];
  message: string | null;
  seconds: number;
}

export interface Preview {
  columns: string[];
  rows: unknown[][];
}

export interface Project {
  id: number;
  name: string;
  is_default: boolean;
  display_currency?: string | null;
}

export interface Metric {
  id: number;
  dataset_id: number;
  name: string;
  description: string;
  sql: string;
  currency: string | null;
}

export interface DashboardFilter {
  dataset_id: number;
  column: string;
  op: "eq" | "between";
  value: string | [string, string];
}

export interface ChartSpec {
  type: "bar" | "line" | "pie" | "stat" | "none";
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

export interface ChangeBadge {
  text: string;
  direction: "up" | "down";
  pct: number;
  value: number;
  prior_value: number;
  period: string;
  prior_period: string;
}

export interface DashboardItemView {
  item_id: number;
  chart_id: number;
  dataset_id: number;
  title: string;
  question: string;
  sql: string;
  position: number;
  sentence?: string;
  refused?: string;
  chart?: ChartSpec;
  currency?: string | null;
  badge?: ChangeBadge | null;
  filtered?: boolean;
}

export interface DashboardView {
  project_id: number;
  items: DashboardItemView[];
}

export interface ExplainContributorRow {
  category: string;
  prior: number;
  current: number;
  change: number;
  share_pct?: number;
}

export interface ExplainCategory {
  column: string;
  rows: ExplainContributorRow[];
}

export interface ExplainResult {
  measure_label: string;
  period: string;
  prior_period: string;
  value: number;
  prior_value: number;
  change: number;
  additive: boolean;
  currency: string | null;
  categories: ExplainCategory[];
  cautions: string[];
  seconds: number;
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
