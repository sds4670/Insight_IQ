import { useCallback, useEffect, useState } from "react";
import { downloadPdf, getDashboard, unpinChart } from "../api";
import type { DashboardView } from "../types";

export default function Dashboard({ projectId }: { projectId: number | null }) {
  const [dash, setDash] = useState<DashboardView | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const reload = useCallback(() => {
    if (projectId == null) return;
    getDashboard(projectId).then(setDash).catch(() => setDash(null));
  }, [projectId]);
  useEffect(reload, [reload]);

  const items = dash?.items ?? [];

  return (
    <section className="max-w-3xl">
      <h1 className="text-xl font-semibold text-accent">Dashboard</h1>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button type="button" disabled={busy || items.length === 0}
          onClick={async () => {
            if (projectId == null) return;
            setBusy(true); setMsg("");
            try {
              await downloadPdf(`/api/projects/${projectId}/dashboard/pdf`, "dashboard.pdf");
              setMsg("PDF downloaded.");
            } catch (e) {
              setMsg((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
          className="rounded bg-accent px-4 py-2 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50">
          {busy ? "Preparing…" : "Export PDF"}
        </button>
        {msg && <span className="text-gray-700">{msg}</span>}
      </div>

      {items.length === 0 ? (
        <p className="mt-4 text-gray-600">
          Nothing pinned yet. Open a saved chart and pin it to see it here.
        </p>
      ) : (
        <ul className="mt-4 space-y-3">
          {items.map((it) => (
            <li key={it.chart_id}
              className="flex items-center justify-between rounded border border-gray-200 p-3">
              <div className="min-w-0">
                <p className="truncate font-medium text-gray-800" title={it.title}>{it.title}</p>
                <p className="mt-1 truncate text-gray-500" title={it.question}>{it.question}</p>
              </div>
              <button type="button"
                onClick={() => {
                  if (projectId == null) return;
                  unpinChart(projectId, it.chart_id).then(reload);
                }}
                className="ml-3 min-h-11 shrink-0 rounded border border-gray-300 px-3 py-1 text-gray-700 hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0">
                Unpin
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
