import { useCallback, useEffect, useState } from "react";
import {
  downloadPdf, explainDashboardItem, filterDashboard, friendlyError, getDashboard, getDataset,
  unpinChart,
} from "../api";
import type { Dataset, DashboardFilter, DashboardItemView, DashboardView, ExplainResult } from "../types";
import ChangePanel from "./ChangePanel";
import PageHeader from "./PageHeader";
import { TilePreview } from "./Datasets";

const DATE_PRESETS = [
  { label: "Last 30 days", days: 30 },
  { label: "Last 90 days", days: 90 },
  { label: "This year", days: null as number | null, yearStart: true },
  { label: "All time", days: null as number | null, all: true },
];

function presetRange(preset: typeof DATE_PRESETS[number]): { from: string; to: string } {
  const today = new Date();
  const to = today.toISOString().slice(0, 10);
  if (preset.all) return { from: "", to: "" };
  if (preset.yearStart) return { from: `${today.getFullYear()}-01-01`, to };
  const from = new Date(today);
  from.setDate(from.getDate() - (preset.days ?? 0));
  return { from: from.toISOString().slice(0, 10), to };
}

const CURRENCY_SYMBOLS: Record<string, string> = { GBP: "£", USD: "$", EUR: "€", JPY: "¥" };

// A KPI-card number, compacted to a short form (1.2M / 3.4K) -- same rounding spirit as
// the backend's own _fmt_number, just for the one extra case (a trend card's own last
// value) that has no pre-formatted "display" string.
function fmtCompact(v: number, currency?: string | null): string {
  const sym = currency ? (CURRENCY_SYMBOLS[currency] ?? `${currency} `) : "";
  const abs = Math.abs(v);
  if (abs >= 1_000_000) return `${sym}${(v / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${sym}${(v / 1_000).toFixed(1)}K`;
  return `${sym}${v.toLocaleString(undefined, { maximumFractionDigits: 2 })}`;
}

// A plain inline sparkline (no axes/legend) -- decorative only, like the small trend
// icon in a PowerBI-style KPI card. Built from the same series data the full line chart
// already uses, so it is never a second query or a made-up number.
function Sparkline({ data }: { data: { value: number }[] }) {
  if (data.length < 2) return null;
  const vals = data.map((d) => d.value);
  const min = Math.min(...vals), max = Math.max(...vals);
  const range = max - min || 1;
  const points = vals
    .map((v, i) => `${(i / (vals.length - 1)) * 100},${22 - ((v - min) / range) * 20}`)
    .join(" ");
  return (
    <svg viewBox="0 0 100 24" preserveAspectRatio="none" className="mt-1 h-6 w-full" aria-hidden="true">
      <polyline points={points} fill="none" stroke="#1f7a5c" strokeWidth="2" />
    </svg>
  );
}

// Dashboard layout: a dense row of KPI cards (like a PowerBI/ops-dashboard header strip)
// above the larger chart tiles. A card that has a real change badge + series (the
// AutoDash "date" tile) is shown as a compact number + trend arrow + sparkline, using
// only data the backend already computed -- never a fabricated trend.
function TileCard({
  it, compact, filtersActive, onUnpin, onSlice, onExplain,
}: {
  it: DashboardItemView; compact: boolean; filtersActive: boolean;
  onUnpin: () => void; onSlice: (column: string, value: string) => void; onExplain: () => Promise<ExplainResult>;
}) {
  const isTrendCard = compact && !it.refused && it.chart?.type === "line" && !!it.chart.data?.length && !!it.badge;
  return (
    <li className={`flex h-full min-w-0 flex-col rounded-card border border-hairline border-l-4 border-l-accent bg-surface-card shadow-subtle transition-shadow hover:shadow-md ${compact ? "p-3" : "p-6"}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className={`line-clamp-2 font-medium text-ink-primary ${compact ? "text-body" : "text-card-title"}`} title={it.title}>{it.title}</p>
          {!compact && <p className="mt-1 truncate text-body text-ink-secondary" title={it.question}>{it.question}</p>}
        </div>
        <button type="button" aria-label={`Unpin ${it.title}`} onClick={onUnpin}
          title="Unpin"
          className="shrink-0 rounded-control border border-hairline p-1.5 text-ink-secondary hover:bg-surface-page hover:text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent">
          ✕
        </button>
      </div>
      {filtersActive && !it.filtered && (
        <p className="mt-1 inline-block rounded bg-surface-page px-2 py-0.5 text-body text-ink-secondary">Not filtered</p>
      )}
      {it.refused ? (
        <p className="mt-2 text-amber-700">{it.refused}</p>
      ) : isTrendCard ? (
        <div className="mt-1 flex flex-1 flex-col justify-end">
          <p className="text-kpi-value font-bold tracking-tight text-accent">
            {fmtCompact(it.chart!.data![it.chart!.data!.length - 1].value, it.currency)}
          </p>
          <Sparkline data={it.chart!.data!} />
        </div>
      ) : (
        it.chart && (
          <div className={compact ? "mt-1 min-w-0 flex-1" : "mt-2 min-w-0 flex-1"}>
            <TilePreview chart={it.chart} sentence={it.sentence} onSlice={onSlice} />
          </div>
        )
      )}
      {it.badge && (
        filtersActive ? (
          <p className="mt-1 text-gray-600">Clear filters to see what changed.</p>
        ) : (
          <ChangePanel badge={it.badge} question={it.question} sql={it.sql}
            datasetId={it.dataset_id} onLoad={onExplain} />
        )
      )}
    </li>
  );
}

function isKpiStripItem(it: DashboardItemView): boolean {
  if (it.refused) return false;
  if (it.chart?.type === "stat") return true;
  return it.chart?.type === "line" && !!it.badge;
}

export default function Dashboard({ projectId }: { projectId: number | null }) {
  const [dash, setDash] = useState<DashboardView | null>(null);
  const [datasets, setDatasets] = useState<Record<number, Dataset>>({});
  const [filters, setFilters] = useState<DashboardFilter[]>([]);
  const [dateDraft, setDateDraft] = useState<Record<number, { from: string; to: string }>>({});
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const reload = useCallback(() => {
    if (projectId == null) return;
    setFilters([]);
    getDashboard(projectId).then(setDash).catch(() => setDash(null));
  }, [projectId]);
  useEffect(reload, [reload]);

  const items = dash?.items ?? [];
  const statItems = items.filter(isKpiStripItem);
  const chartItems = items.filter((it) => !isKpiStripItem(it));

  useEffect(() => {
    const missing = [...new Set(items.map((it) => it.dataset_id))].filter((id) => !datasets[id]);
    if (missing.length === 0) return;
    Promise.all(missing.map((id) => getDataset(id).catch(() => null))).then((ds) => {
      setDatasets((prev) => {
        const next = { ...prev };
        ds.forEach((d) => { if (d) next[d.id] = d; });
        return next;
      });
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items.map((it) => it.dataset_id).join(",")]);

  function applyFilters(next: DashboardFilter[]) {
    setFilters(next);
    if (projectId == null) return;
    if (next.length === 0) { reload(); return; }
    filterDashboard(projectId, next).then(setDash).catch(() => {});
  }

  function setCategoryFilter(datasetId: number, column: string, value: string) {
    const rest = filters.filter((f) => !(f.dataset_id === datasetId && f.column === column));
    applyFilters(value ? [...rest, { dataset_id: datasetId, column, op: "eq", value }] : rest);
  }

  function setDateFilter(datasetId: number, column: string, from: string, to: string) {
    const rest = filters.filter((f) => !(f.dataset_id === datasetId && f.column === column));
    applyFilters(from && to
      ? [...rest, { dataset_id: datasetId, column, op: "between", value: [from, to] }] : rest);
  }

  function removeFilter(datasetId: number, column: string) {
    applyFilters(filters.filter((f) => !(f.dataset_id === datasetId && f.column === column)));
  }

  const categoryCols = (ds: Dataset) =>
    ds.columns.filter((c) => c.confirmed && (c.category_values?.length ?? 0) > 0);
  const dateCol = (ds: Dataset) =>
    ds.columns.find((c) => c.confirmed && c.is_date_like && c.date_format);
  const datasetIds = [...new Set(items.map((it) => it.dataset_id))];
  const dsNames = datasetIds.map((id) => datasets[id]?.name).filter(Boolean).join(", ");
  const refreshedAt = dash ? new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";

  return (
    <section className="max-w-6xl">
      <PageHeader title="Dashboard"
        subtitle={dsNames ? `Data: ${dsNames} · refreshed ${refreshedAt}` : undefined}
        actions={
          <>
            <button type="button" disabled={busy || items.length === 0 || filters.length > 0}
              onClick={async () => {
                if (projectId == null) return;
                setBusy(true); setMsg("");
                try {
                  await downloadPdf(`/api/projects/${projectId}/dashboard/pdf`, "dashboard.pdf");
                  setMsg("PDF downloaded.");
                } catch (e) {
                  setMsg(friendlyError(e));
                } finally {
                  setBusy(false);
                }
              }}
              className="min-h-[44px] rounded-control bg-accent px-4 py-2 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50 md:min-h-0">
              {busy ? "Preparing…" : "Export PDF"}
            </button>
          </>
        } />
      <div className="mt-2 flex flex-wrap items-center gap-3 text-body">
        {filters.length > 0 && <span className="text-ink-secondary">Clear filters to export.</span>}
        {msg && <span className="text-ink-secondary">{msg}</span>}
      </div>

      {datasetIds.length > 0 && (
        <div className="mt-4 rounded-card border border-hairline bg-surface-card p-4 shadow-subtle">
          {datasetIds.map((id) => {
            const ds = datasets[id];
            if (!ds) return null;
            const dcol = dateCol(ds);
            const draft = dateDraft[id] ?? { from: "", to: "" };
            return (
              <div key={id} className="flex flex-wrap items-end gap-3">
                {dcol && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    {DATE_PRESETS.map((preset) => (
                      <button key={preset.label} type="button"
                        onClick={() => {
                          const r = presetRange(preset);
                          setDateDraft((p) => ({ ...p, [id]: r }));
                          setDateFilter(id, dcol.name, r.from, r.to);
                        }}
                        className="min-h-[36px] rounded-control border border-hairline px-3 py-1 text-body text-ink-secondary hover:border-accent hover:text-accent focus:outline-none focus:ring-2 focus:ring-accent">
                        {preset.label}
                      </button>
                    ))}
                  </div>
                )}
                {categoryCols(ds).map((c) => {
                  const active = filters.find((f) => f.dataset_id === id && f.column === c.name);
                  return (
                    <label key={c.name} className="text-ink-secondary">
                      <span className="block text-body">{c.name}</span>
                      <select
                        value={typeof active?.value === "string" ? active.value : ""}
                        onChange={(e) => setCategoryFilter(id, c.name, e.target.value)}
                        className="min-h-[44px] rounded-control border border-hairline px-2 py-1 text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0">
                        <option value="">All</option>
                        {(c.category_values ?? []).map((v) => <option key={v} value={v}>{v}</option>)}
                      </select>
                    </label>
                  );
                })}
                {dcol && (
                  <div className="flex items-end gap-2">
                    <label className="text-ink-secondary">
                      <span className="block text-body">{dcol.name} from</span>
                      <input type="date" value={draft.from}
                        onChange={(e) => setDateDraft((p) => ({ ...p, [id]: { ...draft, from: e.target.value } }))}
                        onBlur={() => setDateFilter(id, dcol.name, draft.from, draft.to)}
                        className="min-h-[44px] rounded-control border border-hairline px-2 py-1 text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0" />
                    </label>
                    <label className="text-ink-secondary">
                      <span className="block text-body">to</span>
                      <input type="date" value={draft.to}
                        onChange={(e) => setDateDraft((p) => ({ ...p, [id]: { ...draft, to: e.target.value } }))}
                        onBlur={() => setDateFilter(id, dcol.name, draft.from, draft.to)}
                        className="min-h-[44px] rounded-control border border-hairline px-2 py-1 text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0" />
                    </label>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {filters.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {filters.map((f) => (
            <button key={`${f.dataset_id}-${f.column}`} type="button"
              onClick={() => removeFilter(f.dataset_id, f.column)}
              className="min-h-[36px] rounded-full border border-accent px-3 py-1 text-body text-accent hover:bg-accent hover:text-white focus:outline-none focus:ring-2 focus:ring-accent">
              {f.column} {f.op === "eq" ? "=" : "between"}{" "}
              {Array.isArray(f.value) ? f.value.join(" and ") : f.value} ×
            </button>
          ))}
          <button type="button" onClick={() => applyFilters([])}
            className="min-h-[36px] rounded-full px-3 py-1 text-body text-ink-secondary underline hover:text-ink-primary">
            Clear all
          </button>
        </div>
      )}

      {items.length === 0 ? (
        <p className="mt-4 text-ink-secondary">
          Nothing pinned yet. Open a saved chart and pin it to see it here.
        </p>
      ) : (
        <>
          {statItems.length > 0 && (
            <ul className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {statItems.map((it) => (
                <TileCard key={it.chart_id} it={it} compact filtersActive={filters.length > 0}
                  onUnpin={() => { if (projectId != null) unpinChart(projectId, it.chart_id).then(reload); }}
                  onSlice={(column, value) => setCategoryFilter(it.dataset_id, column, value)}
                  onExplain={() => explainDashboardItem(it.item_id)} />
              ))}
            </ul>
          )}
          {chartItems.length > 0 && (
            <ul className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
              {chartItems.map((it) => (
                <TileCard key={it.chart_id} it={it} compact={false} filtersActive={filters.length > 0}
                  onUnpin={() => { if (projectId != null) unpinChart(projectId, it.chart_id).then(reload); }}
                  onSlice={(column, value) => setCategoryFilter(it.dataset_id, column, value)}
                  onExplain={() => explainDashboardItem(it.item_id)} />
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
