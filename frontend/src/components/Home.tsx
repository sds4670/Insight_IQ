import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getSuggestions, listDatasets } from "../api";
import type { Dataset } from "../types";
import Icon from "./Icon";

type Recent = { question: string; ts: number };

function readRecent(): Recent[] {
  try {
    return JSON.parse(localStorage.getItem("iq_recent") || "[]");
  } catch {
    return [];
  }
}

export default function Home({ projectId }: { projectId: number | null }) {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [datasetId, setDatasetId] = useState<number | null>(null);
  const [question, setQuestion] = useState("");
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const recent = readRecent();
  const navigate = useNavigate();

  useEffect(() => {
    if (projectId == null) return;
    listDatasets(projectId)
      .then((ds) => { setDatasets(ds); setDatasetId((c) => c ?? ds[0]?.id ?? null); })
      .catch(() => setDatasets([]));
  }, [projectId]);

  useEffect(() => {
    if (datasetId == null) { setSuggestions([]); return; }
    getSuggestions(datasetId).then(setSuggestions).catch(() => setSuggestions([]));
  }, [datasetId]);

  const current = datasets.find((d) => d.id === datasetId);

  function go(q: string) {
    if (datasetId == null || !q.trim()) return;
    navigate("/ask", { state: { question: q, datasetId, run: true } });
  }

  // A chip runs the question only when the dataset's types are confirmed; otherwise it
  // fills the box so the owner can review before asking.
  function pickSuggestion(q: string) {
    if (current?.confirmed) go(q);
    else setQuestion(q);
  }

  return (
    <section className="mx-auto max-w-4xl">
      <h1 className="text-2xl font-semibold text-gray-900">What do you want to know?</h1>

      <form
        onSubmit={(e) => { e.preventDefault(); go(question); }}
        className="mt-4 rounded-xl border border-gray-200 bg-white p-4 shadow-sm"
      >
        <label htmlFor="home-q" className="sr-only">Ask a question</label>
        <input
          id="home-q" type="text" value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder={current ? `Ask a question about ${current.name}` : "Ask a question about your data"}
          className="w-full rounded-lg border border-gray-300 p-3 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent"
        />
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <label className="flex min-w-0 max-w-full items-center gap-2 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2">
            <Icon name="datasets" size={18} className="shrink-0 text-gray-500" />
            <span className="sr-only">Dataset</span>
            <select
              aria-label="Dataset"
              value={datasetId ?? ""}
              onChange={(e) => setDatasetId(e.target.value ? Number(e.target.value) : null)}
              className="min-w-0 max-w-full truncate bg-transparent focus:outline-none"
            >
              {datasets.length === 0 && <option value="">No datasets</option>}
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} — {d.row_count} rows{d.column_count ? ` · ${d.column_count} columns` : ""}
                </option>
              ))}
            </select>
          </label>
          <button
            type="submit"
            disabled={datasetId == null}
            className="flex items-center gap-2 rounded-lg bg-accent px-5 py-2.5 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50"
          >
            Ask now <Icon name="chevronRight" size={16} />
          </button>
        </div>
      </form>

      {suggestions.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-gray-500">Suggested</span>
          {suggestions.map((s) => (
            <button
              key={s} type="button" onClick={() => pickSuggestion(s)}
              className="truncate rounded-lg border border-gray-200 bg-white px-3 py-2 text-gray-700 hover:border-accent hover:text-accent focus:outline-none focus:ring-2 focus:ring-accent"
              style={{ maxWidth: "15rem" }}
            >
              {s}
            </button>
          ))}
        </div>
      )}

      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <Link
          to="/dashboard"
          className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm hover:border-accent focus:outline-none focus:ring-2 focus:ring-accent"
        >
          <h2 className="font-semibold text-gray-900">Dashboards</h2>
          <div className="mt-3 flex items-center gap-3 text-gray-700">
            <Icon name="dashboards" size={20} className="text-accent" />
            <span>Open your pinned charts and export a PDF.</span>
            <Icon name="chevronRight" size={16} className="ml-auto text-gray-400" />
          </div>
        </Link>
        <Link
          to={recent[0] ? "/ask" : "/ask"}
          state={recent[0] ? { question: recent[0].question, datasetId, run: false } : undefined}
          className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm hover:border-accent focus:outline-none focus:ring-2 focus:ring-accent"
        >
          <h2 className="font-semibold text-gray-900">Recent questions</h2>
          <div className="mt-3 flex items-center gap-3 text-gray-700">
            <Icon name="ask" size={20} className="text-accent" />
            <span className="truncate">{recent[0] ? recent[0].question : "Your recent questions will show here."}</span>
            <Icon name="chevronRight" size={16} className="ml-auto text-gray-400" />
          </div>
        </Link>
      </div>
    </section>
  );
}
