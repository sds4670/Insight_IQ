import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { ask, getSuggestions, listDatasets, pinChart, saveChart } from "../api";
import type { AnswerResponse, ChartSpec, Dataset, ThreadTurn } from "../types";
import Icon from "./Icon";

function Chart({ chart, viz }: { chart: ChartSpec; viz: "bar" | "line" }) {
  if (chart.type === "stat") {
    return <p className="mt-2 text-3xl font-semibold text-accent">{chart.display ?? String(chart.value)}</p>;
  }
  if (chart.type === "bar" || chart.type === "line") {
    return (
      <div className="mt-3 h-72 w-full">
        <ResponsiveContainer width="100%" height="100%">
          {viz === "bar" ? (
            <BarChart data={chart.data}>
              <CartesianGrid strokeDasharray="3 3" stroke="#eef0f1" />
              <XAxis dataKey="name" tick={{ fontSize: 14 }} /><YAxis tick={{ fontSize: 14 }} /><Tooltip />
              <Bar dataKey="value" fill="#1f7a5c" radius={[4, 4, 0, 0]} />
            </BarChart>
          ) : (
            <LineChart data={chart.data}>
              <CartesianGrid strokeDasharray="3 3" stroke="#eef0f1" />
              <XAxis dataKey="name" tick={{ fontSize: 14 }} /><YAxis tick={{ fontSize: 14 }} /><Tooltip />
              <Line dataKey="value" stroke="#1f7a5c" strokeWidth={2} dot={false} />
            </LineChart>
          )}
        </ResponsiveContainer>
      </div>
    );
  }
  return null;
}

function pushRecent(question: string) {
  try {
    const prev: { question: string; ts: number }[] = JSON.parse(localStorage.getItem("iq_recent") || "[]");
    const next = [{ question, ts: Date.now() }, ...prev.filter((r) => r.question !== question)].slice(0, 5);
    localStorage.setItem("iq_recent", JSON.stringify(next));
  } catch { /* ignore */ }
}

function rowsOf(chart: ChartSpec): number {
  if (chart.type === "bar" || chart.type === "line") return chart.data?.length ?? 0;
  if (chart.type === "stat") return 1;
  return 0;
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
  const [asked, setAsked] = useState("");
  const [viz, setViz] = useState<"bar" | "line">("bar");
  const [showDetails, setShowDetails] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [note, setNote] = useState("");
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const location = useLocation();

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

  // A question handed over from Home (optionally auto-run).
  useEffect(() => {
    const st = location.state as { question?: string; datasetId?: number; run?: boolean } | null;
    if (!st?.question) return;
    if (st.datasetId != null) setDatasetId(st.datasetId);
    setQuestion(st.question);
    if (st.run) runAsk(st.question, null, st.datasetId ?? datasetId);
    window.history.replaceState({}, "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.key]);

  async function runAsk(q: string, clarificationChoice?: string | null, forceDataset?: number | null) {
    const dsId = forceDataset ?? datasetId;
    if (dsId == null || !q.trim()) return;
    setLoading(true); setError(""); setAnswer(null); setNote(""); setMenuOpen(false);
    setAsked(q);
    try {
      const ans = await ask(dsId, q, { thread, clarificationChoice });
      setAnswer(ans);
      if (ans.chart.type === "line") setViz("line"); else setViz("bar");
      if (ans.clarification) {
        setClarifyFor(q);
      } else {
        setClarifyFor(null); setChoiceText("");
        if (ans.sql) { setThread((t) => [...t, { question: q, sql: ans.sql }].slice(-3)); pushRecent(q); }
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  function newQuestion() {
    setAnswer(null); setQuestion(""); setAsked(""); setError(""); setNote("");
    setThread([]); setClarifyFor(null); setChoiceText(""); setMenuOpen(false);
  }

  async function saveCurrent(pin: boolean) {
    if (answer?.sql == null || datasetId == null) return;
    setNote("");
    try {
      const ch = await saveChart({
        dataset_id: datasetId, title: asked.slice(0, 200), question: asked, sql: answer.sql,
        chart_spec: answer.chart, matched_metric: answer.matched_metric ?? null,
        explanation: answer.explanation, currency: answer.currency,
        prompt_version: answer.versions.prompt, workflow_version: answer.versions.workflow,
      });
      if (pin && projectId != null) { await pinChart(projectId, ch.id); setNote("Pinned to dashboard."); }
      else setNote("Saved to Charts.");
    } catch (e) {
      setNote((e as Error).message);
    }
  }

  const currentDs = datasets.find((d) => d.id === datasetId);
  const dsName = currentDs?.name ?? "your data";
  const canToggleViz = answer && (answer.chart.type === "bar" || answer.chart.type === "line");

  // A chip runs the question only when the dataset's types are confirmed; otherwise it
  // fills the box so the owner can review before asking. Either way it is the normal Ask
  // path (so the SQL cache applies).
  function pickSuggestion(q: string) {
    if (currentDs?.confirmed) runAsk(q);
    else setQuestion(q);
  }

  const suggestionChips = suggestions.length > 0 && (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      <span className="text-gray-500">Suggested</span>
      {suggestions.map((s) => (
        <button key={s} type="button" onClick={() => pickSuggestion(s)}
          className="truncate rounded-lg border border-gray-200 bg-white px-3 py-2 text-gray-700 hover:border-accent hover:text-accent focus:outline-none focus:ring-2 focus:ring-accent"
          style={{ maxWidth: "15rem" }}>
          {s}
        </button>
      ))}
    </div>
  );

  const askForm = (
    <form className="mt-4 rounded-xl border border-gray-200 bg-white p-4 shadow-sm"
      onSubmit={(e) => { e.preventDefault(); runAsk(question); }}>
      <label htmlFor="question" className="sr-only">Your question</label>
      <div className="flex flex-wrap items-center gap-2">
        <input id="question" type="text" value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder={answer ? "Ask a follow-up…" : `Ask about ${dsName}, e.g. what was our total revenue?`}
          className="min-w-0 flex-1 rounded-lg border border-gray-300 p-3 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent" />
        <button type="submit" disabled={loading}
          className="rounded-lg bg-accent px-5 py-2.5 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50">
          {loading ? "Asking…" : "Ask"}
        </button>
      </div>
      {thread.length > 0 && (
        <p className="mt-2 text-gray-500">
          Follow-up aware: using the last {thread.length} question{thread.length > 1 ? "s" : ""} for context.
        </p>
      )}
    </form>
  );

  // Quiet footer: the dataset picker lives here, out of the primary ask row.
  const footer = (
    <div className="mt-2 flex flex-wrap items-center gap-2 text-gray-500">
      <Icon name="datasets" size={16} className="text-gray-400" />
      <label htmlFor="dataset" className="shrink-0">Dataset</label>
      <select id="dataset" aria-label="Dataset" value={datasetId ?? ""}
        onChange={(e) => setDatasetId(e.target.value ? Number(e.target.value) : null)}
        className="min-h-11 max-w-[14rem] truncate rounded-lg border border-gray-200 bg-white px-2 py-1 text-gray-700 focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0">
        {datasets.length === 0 && <option value="">No datasets</option>}
        {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
      </select>
      <span className="shrink-0">Your file is never changed.</span>
    </div>
  );

  return (
    <section className="mx-auto max-w-4xl">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold text-gray-900">Ask your data</h1>
        {answer && (
          <button type="button" onClick={newQuestion}
            className="rounded-lg border border-gray-300 px-3 py-2 text-gray-800 hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent">
            New question
          </button>
        )}
      </div>

      {error && <p role="alert" className="mt-3 text-red-700">{error}</p>}

      {answer && !answer.clarification && (
        <article className="mt-5">
          <h2 className="text-lg font-semibold text-gray-900">{asked}</h2>
          <div className="mt-2 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
            <p className="font-medium text-gray-900">{answer.sentence}</p>
            <p className="mt-1 text-gray-500">
              From {dsName} · {rowsOf(answer.chart)} result row{rowsOf(answer.chart) === 1 ? "" : "s"}
              {answer.cached ? " · from a saved result" : " · using the column types you confirmed"}
            </p>
            {answer.currency && (
              <p className="mt-1 text-gray-500">Amounts are in {answer.currency}.</p>
            )}
            <Chart chart={answer.chart} viz={viz} />

            <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-gray-100 pt-3">
              <button type="button" onClick={() => saveCurrent(true)}
                className="rounded-lg bg-accent px-3 py-2 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent">
                Pin to dashboard
              </button>
              <button type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(`${answer.sentence}\n\n${answer.sql ?? ""}`).then(
                    () => setNote("Copied answer."), () => setNote("Could not copy."));
                }}
                className="flex items-center gap-1 text-gray-700 hover:text-accent focus:outline-none focus:ring-2 focus:ring-accent">
                <Icon name="copy" size={16} /> Copy answer
              </button>

              <div className="relative ml-auto">
                <button type="button" aria-haspopup="true" aria-expanded={menuOpen}
                  aria-label="More actions" onClick={() => setMenuOpen((v) => !v)}
                  className="rounded-lg border border-gray-300 px-3 py-2 text-gray-700 hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent">
                  ⋯
                </button>
                {menuOpen && (
                  <div aria-label="More actions"
                    onKeyDown={(e) => { if (e.key === "Escape") setMenuOpen(false); }}
                    className="absolute right-0 z-10 mt-2 w-60 rounded-lg border border-gray-200 bg-white p-2 text-gray-700 shadow-lg">
                    <button type="button" onClick={() => { saveCurrent(false); setMenuOpen(false); }}
                      className="block w-full rounded-lg px-2 py-2 text-left hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent">
                      Save to charts
                    </button>
                    {canToggleViz && (
                      <label className="flex items-center justify-between gap-2 rounded-lg px-2 py-2">
                        Visualization
                        <select aria-label="Visualization" value={viz}
                          onChange={(e) => setViz(e.target.value as "bar" | "line")}
                          className="rounded-lg border border-gray-300 px-2 py-1 focus:outline-none focus:ring-2 focus:ring-accent">
                          <option value="bar">Bar</option>
                          <option value="line">Line</option>
                        </select>
                      </label>
                    )}
                    {answer.sql && (
                      <button type="button" onClick={() => { setShowDetails((v) => !v); setMenuOpen(false); }}
                        className="block w-full rounded-lg px-2 py-2 text-left hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent">
                        {showDetails ? "Hide details" : "Show details"}
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>

            {answer.sql && showDetails && (
              <div className="mt-3">
                {answer.cached && (
                  <p className="mb-2 text-gray-600">Saved answer: no AI call</p>
                )}
                <code className="block whitespace-pre-wrap break-words rounded-lg bg-gray-50 p-3 text-gray-700">
                  {answer.sql}
                </code>
                {answer.explanation && <p className="mt-1 text-gray-600">{answer.explanation}</p>}
              </div>
            )}
            {answer.explain && answer.explain.length > 0 && (
              <details className="mt-3">
                <summary className="cursor-pointer text-gray-700">Explain this answer</summary>
                <ul className="mt-2 list-disc pl-5 text-gray-700">
                  {answer.explain.map((e) => <li key={e}>{e}</li>)}
                </ul>
              </details>
            )}
            {answer.next_questions && answer.next_questions.length > 0 && (
              <div className="mt-4 border-t border-gray-100 pt-3">
                <p className="text-gray-500">Next questions</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {answer.next_questions.map((nq) => (
                    <button key={nq} type="button" onClick={() => runAsk(nq)}
                      className="truncate rounded-lg border border-gray-200 bg-white px-3 py-2 text-gray-700 hover:border-accent hover:text-accent focus:outline-none focus:ring-2 focus:ring-accent"
                      style={{ maxWidth: "22rem" }}>
                      {nq}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {note && <p className="mt-3 text-gray-600">{note}</p>}
          </div>
        </article>
      )}

      {askForm}
      {suggestionChips}
      {footer}

      {answer?.clarification && clarifyFor && (
        <div className="mt-5 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
          <p className="text-gray-900">{answer.sentence}</p>
          {answer.choices && answer.choices.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Clarification choices">
              {answer.choices.map((ch) => (
                <button key={ch} type="button" disabled={loading} onClick={() => runAsk(clarifyFor, ch)}
                  className="rounded-lg border border-accent px-3 py-1 text-accent hover:bg-accent hover:text-white focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50">
                  {ch}
                </button>
              ))}
            </div>
          )}
          <form className="mt-3 flex gap-2"
            onSubmit={(e) => { e.preventDefault(); if (choiceText.trim()) runAsk(clarifyFor, choiceText); }}>
            <label htmlFor="clarify" className="sr-only">Your answer to the question</label>
            <input id="clarify" type="text" value={choiceText}
              onChange={(e) => setChoiceText(e.target.value)} placeholder="or type your answer"
              className="flex-1 rounded-lg border border-gray-300 p-2 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent" />
            <button type="submit" disabled={loading}
              className="rounded-lg bg-accent px-4 py-2 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50">
              Send
            </button>
          </form>
        </div>
      )}
    </section>
  );
}
