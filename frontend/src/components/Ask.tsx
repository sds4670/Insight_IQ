import { useEffect, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { ask, listDatasets } from "../api";
import type { AnswerResponse, ChartSpec, Dataset, ThreadTurn } from "../types";

function Chart({ chart }: { chart: ChartSpec }) {
  if (chart.type === "stat") {
    return <p className="mt-2 text-3xl font-semibold text-accent">{chart.display ?? String(chart.value)}</p>;
  }
  if (chart.type === "bar" || chart.type === "line") {
    return (
      <div className="mt-3 h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          {chart.type === "bar" ? (
            <BarChart data={chart.data}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" /><YAxis /><Tooltip />
              <Bar dataKey="value" fill="#2563eb" />
            </BarChart>
          ) : (
            <LineChart data={chart.data}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" /><YAxis /><Tooltip />
              <Line dataKey="value" stroke="#2563eb" dot={false} />
            </LineChart>
          )}
        </ResponsiveContainer>
      </div>
    );
  }
  return null;
}

function AnswerView({ ans }: { ans: AnswerResponse }) {
  return (
    <div className="mt-4">
      <p className="text-lg text-gray-900">{ans.sentence}</p>
      {ans.cached && <p className="mt-1 text-xs text-gray-500">Answered from a saved result.</p>}
      <Chart chart={ans.chart} />
      {ans.sql && (
        <details className="mt-3">
          <summary className="cursor-pointer text-accent">How it was calculated</summary>
          <code className="mt-2 block whitespace-pre-wrap break-words rounded bg-gray-50 p-2 text-sm text-gray-700">
            {ans.sql}
          </code>
          {ans.explanation && <p className="mt-1 text-sm text-gray-600">{ans.explanation}</p>}
        </details>
      )}
    </div>
  );
}

export default function Ask({ projectId }: { projectId: number | null }) {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [datasetId, setDatasetId] = useState<number | null>(null);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<AnswerResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [thread, setThread] = useState<ThreadTurn[]>([]);
  const [clarifyFor, setClarifyFor] = useState<string | null>(null);
  const [choiceText, setChoiceText] = useState("");

  useEffect(() => {
    if (projectId == null) return;
    listDatasets(projectId)
      .then((ds) => { setDatasets(ds); setDatasetId((c) => c ?? ds[0]?.id ?? null); })
      .catch(() => setDatasets([]));
  }, [projectId]);

  async function runAsk(q: string, clarificationChoice?: string | null) {
    if (datasetId == null || !q.trim()) return;
    setLoading(true); setError(""); setAnswer(null);
    try {
      const ans = await ask(datasetId, q, { thread, clarificationChoice });
      setAnswer(ans);
      if (ans.clarification) {
        setClarifyFor(q);        // remember what to re-ask once the user picks
      } else {
        setClarifyFor(null);
        setChoiceText("");
        if (ans.sql) setThread((t) => [...t, { question: q, sql: ans.sql }].slice(-3));
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="max-w-3xl">
      <h1 className="text-xl font-semibold text-accent">Ask a question</h1>

      <label className="mt-3 block">
        <span className="text-gray-600">Dataset</span>
        <select
          aria-label="Dataset"
          value={datasetId ?? ""}
          onChange={(e) => setDatasetId(e.target.value ? Number(e.target.value) : null)}
          className="ml-2 rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent"
        >
          {datasets.length === 0 && <option value="">No datasets</option>}
          {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      </label>

      <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); runAsk(question); }}>
        <label htmlFor="question" className="sr-only">Your question</label>
        <input
          id="question" type="text" value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about your data, e.g. what was our total revenue?"
          className="flex-1 rounded border border-gray-300 p-2 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent"
        />
        <button type="submit" disabled={loading}
          className="rounded bg-accent px-4 py-2 text-white hover:bg-accent-hover focus:ring-2 focus:ring-accent disabled:opacity-50">
          {loading ? "Asking..." : "Ask"}
        </button>
      </form>

      {thread.length > 0 && (
        <p className="mt-2 text-xs text-gray-500">
          Follow-up aware: using the last {thread.length} question{thread.length > 1 ? "s" : ""} for context.
        </p>
      )}

      {error && <p role="alert" className="mt-3 text-red-700">{error}</p>}
      {answer && <AnswerView ans={answer} />}

      {answer?.clarification && clarifyFor && (
        <div className="mt-3">
          {answer.choices && answer.choices.length > 0 && (
            <div className="flex flex-wrap gap-2" role="group" aria-label="Clarification choices">
              {answer.choices.map((ch) => (
                <button
                  key={ch} type="button" disabled={loading}
                  onClick={() => runAsk(clarifyFor, ch)}
                  className="rounded border border-accent px-3 py-1 text-accent hover:bg-accent hover:text-white focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50"
                >
                  {ch}
                </button>
              ))}
            </div>
          )}
          <form
            className="mt-2 flex gap-2"
            onSubmit={(e) => { e.preventDefault(); if (choiceText.trim()) runAsk(clarifyFor, choiceText); }}
          >
            <label htmlFor="clarify" className="sr-only">Your answer to the question</label>
            <input
              id="clarify" type="text" value={choiceText}
              onChange={(e) => setChoiceText(e.target.value)}
              placeholder="or type your answer"
              className="flex-1 rounded border border-gray-300 p-2 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent"
            />
            <button type="submit" disabled={loading}
              className="rounded bg-accent px-4 py-2 text-white hover:bg-accent-hover focus:ring-2 focus:ring-accent disabled:opacity-50">
              Send
            </button>
          </form>
        </div>
      )}
    </section>
  );
}
