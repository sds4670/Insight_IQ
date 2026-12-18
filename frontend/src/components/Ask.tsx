import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import {
  ask, getSuggestions, listDatasets, parseCurrencyRequest, pinChart, saveChart, setProjectCurrency,
} from "../api";
import type { AnswerResponse, ChartSpec, Dataset, ThreadTurn } from "../types";
import Icon from "./Icon";
import PageHeader from "./PageHeader";
import { Button, Card, Chip, SkeletonLines, useToast } from "./ui";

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

type Recent = { question: string; ts: number };

function readRecent(): Recent[] {
  try {
    return JSON.parse(localStorage.getItem("iq_recent") || "[]");
  } catch {
    return [];
  }
}

function pushRecent(question: string): Recent[] {
  const prev = readRecent();
  const next = [{ question, ts: Date.now() }, ...prev.filter((r) => r.question !== question)].slice(0, 5);
  try {
    localStorage.setItem("iq_recent", JSON.stringify(next));
  } catch { /* ignore */ }
  return next;
}

function fmtTs(ts: number): string {
  return new Date(ts).toLocaleString(undefined, {
    day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit",
  });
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
  const [menuOpen, setMenuOpen] = useState(false);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [recent, setRecent] = useState<Recent[]>(() => readRecent());
  const location = useLocation();
  const toast = useToast();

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

  // A question handed over from Home, or a dashboard tile's "Ask about" follow-up
  // (optionally with the tile's own question+SQL seeded as the prior thread turn, and
  // optionally auto-run).
  useEffect(() => {
    const st = location.state as
      { question?: string; datasetId?: number; run?: boolean; thread?: ThreadTurn[] } | null;
    if (!st?.question) return;
    if (st.datasetId != null) setDatasetId(st.datasetId);
    if (st.thread) setThread(st.thread);
    setQuestion(st.question);
    if (st.run) runAsk(st.question, null, st.datasetId ?? datasetId);
    window.history.replaceState({}, "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.key]);

  // CURRENCY-1: a fresh (non-clarification) question may be a currency-change request
  // ("show this in dollars instead") rather than a real data question. A cheap keyword
  // check on the backend gates the one place an LLM is used for this -- most questions
  // never reach it. Any plain question answers exactly as before.
  async function maybeChangeCurrency(q: string): Promise<boolean> {
    if (projectId == null) return false;
    try {
      const { currency } = await parseCurrencyRequest(projectId, q);
      if (!currency) return false;
      await setProjectCurrency(projectId, currency);
      toast("success", `Now showing money amounts in ${currency}.`);
      setTimeout(() => window.location.reload(), 600);
      return true;
    } catch {
      return false;   // not a recognised currency request (or the check failed) -> ask normally
    }
  }

  async function runAsk(q: string, clarificationChoice?: string | null, forceDataset?: number | null) {
    const dsId = forceDataset ?? datasetId;
    if (dsId == null || !q.trim()) return;
    if (!clarificationChoice && await maybeChangeCurrency(q)) return;
    setLoading(true); setError(""); setAnswer(null); setMenuOpen(false);
    setAsked(q);
    try {
      const ans = await ask(dsId, q, { thread, clarificationChoice });
      setAnswer(ans);
      if (ans.chart.type === "line") setViz("line"); else setViz("bar");
      if (ans.clarification) {
        setClarifyFor(q);
      } else {
        setClarifyFor(null); setChoiceText("");
        if (ans.sql) { setThread((t) => [...t, { question: q, sql: ans.sql }].slice(-3)); setRecent(pushRecent(q)); }
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  function newQuestion() {
    setAnswer(null); setQuestion(""); setAsked(""); setError("");
    setThread([]); setClarifyFor(null); setChoiceText(""); setMenuOpen(false);
  }

  async function saveCurrent(pin: boolean) {
    if (answer?.sql == null || datasetId == null) return;
    try {
      const ch = await saveChart({
        dataset_id: datasetId, title: asked.slice(0, 200), question: asked, sql: answer.sql,
        chart_spec: answer.chart, matched_metric: answer.matched_metric ?? null,
        explanation: answer.explanation, currency: answer.currency,
        prompt_version: answer.versions.prompt, workflow_version: answer.versions.workflow,
      });
      if (pin && projectId != null) { await pinChart(projectId, ch.id); toast("success", "Pinned to dashboard."); }
      else toast("success", "Saved to charts.");
    } catch (e) {
      toast("error", (e as Error).message);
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
      <span className="text-body text-ink-secondary">Suggested</span>
      {suggestions.map((s) => (
        <Chip key={s} onClick={() => pickSuggestion(s)} className="max-w-[15rem]">{s}</Chip>
      ))}
    </div>
  );

  // Sticky bottom question bar: suggestion chips sit just above it, the input/Ask button
  // and the dataset picker stay anchored at the foot of the scroll area.
  const askForm = (
    <div className="sticky bottom-0 -mx-1 bg-surface-page px-1 pb-1 pt-3">
      {suggestionChips}
      <form className="mt-2 rounded-card border border-hairline bg-surface-card p-4 shadow-subtle"
        onSubmit={(e) => { e.preventDefault(); runAsk(question); }}>
        <label htmlFor="question" className="sr-only">Your question</label>
        <div className="flex flex-wrap items-center gap-2">
          <input id="question" type="text" value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={answer ? "Ask a follow-up…" : `Ask about ${dsName}, e.g. what was our total revenue?`}
            className="min-h-[44px] min-w-0 flex-1 rounded-control border border-hairline p-3 text-body text-ink-primary focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent" />
          <Button type="submit" disabled={loading}>{loading ? "Asking…" : "Ask"}</Button>
        </div>
        {thread.length > 0 && (
          <p className="mt-2 text-body text-ink-secondary">
            Follow-up aware: using the last {thread.length} question{thread.length > 1 ? "s" : ""} for context.
          </p>
        )}
      </form>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-body text-ink-secondary">
        <Icon name="datasets" size={16} className="text-ink-secondary" />
        <label htmlFor="dataset" className="shrink-0">Dataset</label>
        <select id="dataset" aria-label="Dataset" value={datasetId ?? ""}
          onChange={(e) => setDatasetId(e.target.value ? Number(e.target.value) : null)}
          className="min-h-[44px] max-w-[14rem] truncate rounded-control border border-hairline bg-surface-card px-2 py-1 text-ink-secondary focus:outline-none focus:ring-2 focus:ring-accent md:min-h-[40px]">
          {datasets.length === 0 && <option value="">No datasets</option>}
          {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
        <span className="shrink-0">Your file is never changed.</span>
      </div>
    </div>
  );

  // Left rail: an always-available "New question" action plus the recent-questions list
  // this page already saves (pushRecent) but, until now, never displayed anywhere.
  const recentRail = (
    <div className="w-full shrink-0 lg:w-72">
      <Button onClick={newQuestion} className="w-full gap-2">
        <Icon name="plus" size={16} /> New question
      </Button>
      <Card className="mt-4">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold text-ink-primary">Recent questions</h2>
          <span className="text-body text-ink-secondary">{recent.length}</span>
        </div>
        {recent.length === 0 ? (
          <p className="mt-2 text-body text-ink-secondary">Your questions will appear here.</p>
        ) : (
          <ul className="mt-2 flex flex-col gap-2">
            {recent.map((r) => (
              <li key={r.ts}>
                <button type="button" aria-label={`Ask again: ${r.question}`}
                  onClick={() => { setQuestion(r.question); runAsk(r.question); }}
                  className="w-full rounded-control border border-hairline px-3 py-2 text-left hover:border-accent focus:outline-none focus:ring-2 focus:ring-accent">
                  <p className="truncate text-body text-ink-primary">{r.question}</p>
                  <p className="mt-0.5 text-body text-ink-secondary">Answered · {fmtTs(r.ts)}</p>
                </button>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-body text-ink-secondary">
          Each answer is saved with its question on this device (the last 5 are kept).
        </p>
      </Card>
    </div>
  );

  return (
    <section className="mx-auto max-w-6xl">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start">
        {recentRail}
        <div className="min-w-0 flex-1">
      <PageHeader title="Ask your data" />

      {error && <p role="alert" className="mt-3 text-body text-red-700">{error}</p>}

      {loading && !answer && (
        <Card className="mt-5">
          <SkeletonLines lines={4} />
        </Card>
      )}

      {answer && !answer.clarification && (
        <article className="mt-5">
          <h2 className="text-card-title font-semibold text-ink-primary">{asked}</h2>
          <Card className="mt-2">
            <p className="text-[20px] font-medium leading-snug text-ink-primary">{answer.sentence}</p>
            <p className="mt-1 text-body text-ink-secondary">
              From {dsName} · {rowsOf(answer.chart)} result row{rowsOf(answer.chart) === 1 ? "" : "s"}
              {answer.cached ? " · from a saved result" : " · using the column types you confirmed"}
            </p>
            {answer.currency && (
              <p className="mt-1 text-body text-ink-secondary">Amounts are in {answer.currency}.</p>
            )}
            {answer.explanation && <p className="mt-1 text-body text-ink-secondary">{answer.explanation}</p>}
            <Chart chart={answer.chart} viz={viz} />

            <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-hairline pt-3">
              <Button onClick={() => saveCurrent(true)}>Pin to dashboard</Button>
              <Button variant="ghost"
                onClick={() => {
                  navigator.clipboard?.writeText(`${answer.sentence}\n\n${answer.sql ?? ""}`).then(
                    () => toast("success", "Copied answer."), () => toast("error", "Could not copy."));
                }}
                className="gap-1">
                <Icon name="copy" size={16} /> Copy answer
              </Button>

              <div className="relative ml-auto">
                <button type="button" aria-haspopup="true" aria-expanded={menuOpen}
                  aria-label="More actions" onClick={() => setMenuOpen((v) => !v)}
                  className="min-h-[44px] rounded-control border border-hairline px-3 py-2 text-ink-secondary hover:bg-surface-page focus:outline-none focus:ring-2 focus:ring-accent md:min-h-[40px]">
                  ⋯
                </button>
                {menuOpen && (
                  <div aria-label="More actions"
                    onKeyDown={(e) => { if (e.key === "Escape") setMenuOpen(false); }}
                    className="absolute right-0 z-10 mt-2 w-60 rounded-control border border-hairline bg-surface-card p-2 text-ink-secondary shadow-subtle">
                    <button type="button" onClick={() => { saveCurrent(false); setMenuOpen(false); }}
                      className="block min-h-[44px] w-full rounded-control px-2 py-2 text-left hover:bg-surface-page focus:outline-none focus:ring-2 focus:ring-accent md:min-h-[40px]">
                      Save to charts
                    </button>
                    {canToggleViz && (
                      <label className="flex items-center justify-between gap-2 rounded-control px-2 py-2">
                        Visualization
                        <select aria-label="Visualization" value={viz}
                          onChange={(e) => setViz(e.target.value as "bar" | "line")}
                          className="rounded-control border border-hairline px-2 py-1 focus:outline-none focus:ring-2 focus:ring-accent">
                          <option value="bar">Bar</option>
                          <option value="line">Line</option>
                        </select>
                      </label>
                    )}
                  </div>
                )}
              </div>
            </div>

            {answer.sql && (
              <details className="mt-3">
                <summary className="min-h-[44px] flex cursor-pointer items-center text-body text-accent md:min-h-0">Show SQL</summary>
                <div className="mt-2">
                  {answer.cached && (
                    <p className="mb-2 text-body text-ink-secondary">Saved answer: no AI call</p>
                  )}
                  <div className="flex items-start gap-2 rounded-control bg-surface-page p-3">
                    <code className="flex-1 whitespace-pre-wrap break-words font-mono text-body text-ink-primary">
                      {answer.sql}
                    </code>
                    <button type="button" aria-label="Copy SQL"
                      onClick={() => navigator.clipboard?.writeText(answer.sql ?? "").then(
                        () => toast("success", "Copied SQL."), () => toast("error", "Could not copy."))}
                      className="shrink-0 rounded-control p-1.5 text-ink-secondary hover:bg-surface-card hover:text-accent focus:outline-none focus:ring-2 focus:ring-accent">
                      <Icon name="copy" size={16} />
                    </button>
                  </div>
                </div>
              </details>
            )}
            {answer.explain && answer.explain.length > 0 && (
              <details className="mt-3">
                <summary className="cursor-pointer text-body text-ink-secondary">Explain this answer</summary>
                <ul className="mt-2 list-disc pl-5 text-body text-ink-secondary">
                  {answer.explain.map((e) => <li key={e}>{e}</li>)}
                </ul>
              </details>
            )}
            {answer.next_questions && answer.next_questions.length > 0 && (
              <div className="mt-4 border-t border-hairline pt-3">
                <p className="text-body text-ink-secondary">Next questions</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {answer.next_questions.map((nq) => (
                    <Chip key={nq} onClick={() => runAsk(nq)} className="max-w-[22rem]">{nq}</Chip>
                  ))}
                </div>
              </div>
            )}
          </Card>
        </article>
      )}

      {!answer && !loading && <p className="mt-5 text-body text-ink-secondary">Ask a question below to get started.</p>}

      {answer?.clarification && clarifyFor && (
        <Card className="mt-5">
          <p className="text-body text-ink-primary">{answer.sentence}</p>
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
        </Card>
      )}

      {askForm}
        </div>
      </div>
    </section>
  );
}
