import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { friendlyError } from "../api";
import type { ChangeBadge, ExplainResult } from "../types";

const SYMBOLS: Record<string, string> = { GBP: "£", USD: "$", EUR: "€" };

function fmt(v: number, currency: string | null | undefined) {
  const s = v.toLocaleString(undefined, { maximumFractionDigits: 2 });
  return currency ? `${SYMBOLS[currency] ?? currency + " "}${s}` : s;
}

/** INTERACT-1: the clickable badge line + its "What changed" panel, shared by the
 * Dashboard page and the AutoDash propose preview -- same badge shape, same panel, no
 * new chart types. `onLoad` fetches the explain result (either dashboard item or
 * unsaved-tile endpoint); the caller owns which one. */
export default function ChangePanel({
  badge, question, sql, datasetId, onLoad,
}: {
  badge: ChangeBadge; question: string; sql: string | null; datasetId: number | null;
  onLoad: () => Promise<ExplainResult>;
}) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<ExplainResult | null>(null);
  const [followUp, setFollowUp] = useState("");
  const triggerRef = useRef<HTMLButtonElement>(null);
  const navigate = useNavigate();

  async function toggle() {
    if (open) { setOpen(false); triggerRef.current?.focus(); return; }
    setOpen(true);
    if (result) return;
    setLoading(true); setError("");
    try {
      setResult(await onLoad());
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setLoading(false);
    }
  }

  function goToAsk(q: string) {
    if (datasetId == null || !q.trim()) return;
    navigate("/ask", {
      state: { question: q, datasetId, run: false, thread: sql ? [{ question, sql }] : [] },
    });
  }

  return (
    <div className="mt-1">
      <button type="button" ref={triggerRef} onClick={toggle} aria-expanded={open}
        className="min-h-[44px] rounded border border-gray-200 px-2 py-1 text-left text-gray-800 hover:border-accent focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0">
        <span aria-hidden="true">{badge.direction === "up" ? "▲" : "▼"}</span> {badge.text}
      </button>

      {open && (
        <div className="mt-2 rounded border border-gray-300 p-3" role="region" aria-label="What changed">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-gray-900">What changed</h3>
            <button type="button" onClick={toggle}
              className="min-h-[44px] text-gray-600 hover:text-accent focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0">
              Close
            </button>
          </div>
          {loading && <p className="mt-2 text-gray-600" role="status">Loading…</p>}
          {error && <p className="mt-2 text-red-700" role="alert">{error}</p>}
          {result && !loading && (
            <>
              <p className="mt-2 text-gray-900">
                {result.measure_label}: {fmt(result.value, result.currency)} in {result.period},
                vs {fmt(result.prior_value, result.currency)} in {result.prior_period}.
              </p>
              {result.categories.length === 0 && (
                <p className="mt-2 text-gray-600">No category breakdown is available for this tile.</p>
              )}
              {result.categories.map((cat) => (
                <div key={cat.column} className="mt-3 overflow-x-auto">
                  <h4 className="text-gray-700">By {cat.column}</h4>
                  <table className="mt-1 w-full text-left text-base">
                    <thead>
                      <tr>
                        <th className="border-b p-1">{cat.column}</th>
                        <th className="border-b p-1 text-right">prior</th>
                        <th className="border-b p-1 text-right">current</th>
                        <th className="border-b p-1 text-right">change</th>
                        {result.additive && <th className="border-b p-1 text-right">share of change</th>}
                        <th className="border-b p-1"></th>
                      </tr>
                    </thead>
                    <tbody>
                      {cat.rows.map((r) => (
                        <tr key={r.category}>
                          <td className="border-b p-1">{r.category}</td>
                          <td className="border-b p-1 text-right tabular-nums">{fmt(r.prior, result.currency)}</td>
                          <td className="border-b p-1 text-right tabular-nums">{fmt(r.current, result.currency)}</td>
                          <td className="border-b p-1 text-right tabular-nums">{fmt(r.change, result.currency)}</td>
                          {result.additive && (
                            <td className="border-b p-1 text-right tabular-nums">
                              {r.share_pct != null ? `${r.share_pct}%` : "—"}
                            </td>
                          )}
                          <td className="border-b p-1">
                            <button type="button" onClick={() => goToAsk(`Ask about ${r.category}`)}
                              className="min-h-[44px] rounded border border-accent px-2 py-1 text-accent hover:bg-accent hover:text-white focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0">
                              Ask about {r.category}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ))}
              {result.cautions.map((c) => (
                <p key={c} className="mt-2 text-amber-800">{c}</p>
              ))}
              <form className="mt-3 flex gap-2"
                onSubmit={(e) => { e.preventDefault(); goToAsk(followUp); }}>
                <label htmlFor="change-panel-followup" className="sr-only">Ask a follow-up</label>
                <input id="change-panel-followup" value={followUp}
                  onChange={(e) => setFollowUp(e.target.value)} placeholder="Ask a follow-up…"
                  className="min-h-[44px] min-w-0 flex-1 rounded border border-gray-300 px-2 py-1 text-gray-900 focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0" />
                <button type="submit"
                  className="min-h-[44px] rounded bg-accent px-3 py-1 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0">
                  Ask
                </button>
              </form>
            </>
          )}
        </div>
      )}
    </div>
  );
}
