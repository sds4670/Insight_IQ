import { useCallback, useEffect, useState } from "react";
import { deleteChart, listCharts, openChart, pinChart, renameChart } from "../api";
import type { ChartSummary, OpenedChart } from "../types";

function OpenedPanel({ o }: { o: OpenedChart }) {
  return (
    <div className="mt-4 rounded border border-gray-300 p-4">
      <h2 className="text-lg font-semibold text-accent">{o.title}</h2>
      <p className="mt-1 text-gray-600">{o.question}</p>
      {o.data_changed && (
        <p className="mt-2 text-amber-700">
          Data changed since this chart was saved (saved {o.saved_hash}, now {o.current_hash}).
        </p>
      )}
      {o.refused ? (
        <p className="mt-2 text-amber-700">{o.refused}</p>
      ) : (
        <>
          <p className="mt-2 text-gray-900">{o.sentence}</p>
          <details className="mt-2">
            <summary className="cursor-pointer text-accent">How it was calculated</summary>
            <code className="mt-2 block whitespace-pre-wrap break-words rounded bg-gray-50 p-2 text-gray-700">
              {o.sql}
            </code>
            {o.explanation && <p className="mt-1 text-gray-600">Filters: {o.explanation}</p>}
            <p className="mt-1 text-gray-600">Data version: {o.current_hash}</p>
          </details>
        </>
      )}
    </div>
  );
}

export default function Charts({ projectId }: { projectId: number | null }) {
  const [charts, setCharts] = useState<ChartSummary[]>([]);
  const [opened, setOpened] = useState<OpenedChart | null>(null);
  const [msg, setMsg] = useState("");

  const reload = useCallback(() => {
    if (projectId == null) return;
    listCharts(projectId).then(setCharts).catch(() => setCharts([]));
  }, [projectId]);
  useEffect(reload, [reload]);

  return (
    <section className="max-w-3xl">
      <h1 className="text-xl font-semibold text-accent">Saved charts</h1>
      {charts.length === 0 && (
        <p className="mt-2 text-gray-600">
          No saved charts yet. Ask a question, then tap “Save to charts”.
        </p>
      )}
      <ul className="mt-4 space-y-3">
        {charts.map((c) => (
          <li key={c.id} className="rounded border border-gray-200 p-3">
            <p className="font-medium text-gray-800">{c.title}</p>
            <p className="mt-1 text-gray-500">{c.question}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              <button type="button" onClick={() => openChart(c.id).then(setOpened)}
                className="rounded border border-accent px-3 py-1 text-accent hover:bg-accent hover:text-white focus:outline-none focus:ring-2 focus:ring-accent">
                Open
              </button>
              <button type="button"
                onClick={() => {
                  const t = window.prompt("New title", c.title);
                  if (t && t.trim()) renameChart(c.id, t.trim()).then(reload);
                }}
                className="rounded border border-gray-300 px-3 py-1 text-gray-700 hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-accent">
                Rename
              </button>
              <button type="button"
                onClick={() => deleteChart(c.id).then(() => {
                  reload();
                  setOpened((o) => (o && o.id === c.id ? null : o));
                })}
                className="rounded border border-gray-300 px-3 py-1 text-gray-700 hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-accent">
                Delete
              </button>
              <button type="button"
                onClick={() => {
                  if (projectId == null) return;
                  pinChart(projectId, c.id)
                    .then(() => setMsg(`Pinned “${c.title}” to the dashboard.`))
                    .catch((e) => setMsg((e as Error).message));
                }}
                className="rounded border border-accent px-3 py-1 text-accent hover:bg-accent hover:text-white focus:outline-none focus:ring-2 focus:ring-accent">
                Pin to dashboard
              </button>
            </div>
          </li>
        ))}
      </ul>
      {msg && <p className="mt-3 text-gray-700">{msg}</p>}
      {opened && <OpenedPanel o={opened} />}
    </section>
  );
}
