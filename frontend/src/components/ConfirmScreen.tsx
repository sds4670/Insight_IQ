import { useState } from "react";
import { confirmDataset, type ConfirmColumn } from "../api";
import type { Column, Dataset, Unit } from "../types";

const UNIT_LABEL: Record<Unit, string> = {
  money: "money",
  percent: "a percentage",
  count: "a plain count",
  none: "text or other",
};

export function plainGuess(c: Column): string {
  const u = c.suggested_unit;
  if (u === "money") return `${c.name} looks like money in ${c.suggested_currency ?? "your currency"}.`;
  if (u === "percent") return `${c.name} looks like a percentage.`;
  if (u === "count") return `${c.name} looks like a plain count.`;
  return `${c.name} looks like text or other.`;
}

type Draft = {
  unit: Unit;
  currency: string;
  description: string;
  asDate: boolean;
  dateFormat: string;
};

const DATE_FORMATS: { value: string; label: string }[] = [
  { value: "iso_datetime", label: "ISO (YYYY-MM-DD)" },
  { value: "dmy", label: "Day / Month / Year" },
  { value: "mdy", label: "Month / Day / Year" },
];

export default function ConfirmScreen({
  dataset,
  onConfirmed,
}: {
  dataset: Dataset;
  onConfirmed?: (d: Dataset) => void;
}) {
  const [drafts, setDrafts] = useState<Record<number, Draft>>(() =>
    Object.fromEntries(
      dataset.columns.map((c) => [
        c.id,
        {
          unit: c.suggested_unit,
          currency: c.suggested_currency ?? "GBP",
          description: c.description,
          asDate: c.is_date_like,
          // Ambiguous d/m vs m/d has NO default; the owner must pick.
          dateFormat: c.detected_date_format === "ambiguous" ? "" : (c.detected_date_format ?? ""),
        },
      ]),
    ),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // C1: category-value sharing. Eligible columns can share their distinct value names.
  const eligible = dataset.columns.filter((c) => c.values_eligible);
  const [shareCategoryValues, setShareCategoryValues] = useState(
    dataset.share_category_values ?? false,
  );
  const [share, setShare] = useState<Record<number, boolean>>(() =>
    Object.fromEntries(dataset.columns.map((c) => [c.id, c.share_values ?? true])),
  );

  const set = (id: number, patch: Partial<Draft>) =>
    setDrafts((d) => ({ ...d, [id]: { ...d[id], ...patch } }));

  // A date column marked "treat as a date" must have a format chosen first.
  const needsDatePick = dataset.columns.some(
    (c) => c.is_date_like && drafts[c.id].asDate && !drafts[c.id].dateFormat,
  );

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      const columns: ConfirmColumn[] = dataset.columns.map((c) => {
        const dr = drafts[c.id];
        const asDate = c.is_date_like && dr.asDate;
        return {
          name: c.name,
          sql_type: asDate ? "TIMESTAMP" : c.sql_type,
          unit: dr.unit,
          currency: dr.unit === "money" ? dr.currency : null,
          description: dr.description,
          date_format: asDate ? dr.dateFormat : null,
          share_values: share[c.id],
        };
      });
      const updated = await confirmDataset(dataset.id, columns, shareCategoryValues);
      onConfirmed?.(updated);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not confirm.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="max-w-3xl">
      <h1 className="text-xl font-semibold text-accent">Does this look right?</h1>
      <p className="mt-2 text-gray-600">
        We made some guesses about your columns. Change anything that looks wrong,
        then tap Confirm. Nothing is applied until you confirm.
      </p>

      <ul className="mt-4 space-y-4">
        {dataset.columns.map((c) => {
          const d = drafts[c.id];
          return (
            <li key={c.id} className="rounded border border-gray-200 p-4">
              <p className="font-medium text-gray-800">{plainGuess(c)}</p>
              <p className="mt-1 text-gray-500">
                {c.missing_count} missing of {dataset.row_count} rows.
              </p>
              <div className="mt-3 flex flex-wrap gap-3">
                <label className="text-gray-700">
                  This column is{" "}
                  <select
                    aria-label={`Unit for ${c.name}`}
                    value={d.unit}
                    onChange={(e) => set(c.id, { unit: e.target.value as Unit })}
                    className="rounded border border-gray-300 p-2 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent"
                  >
                    {(Object.keys(UNIT_LABEL) as Unit[]).map((u) => (
                      <option key={u} value={u}>
                        {UNIT_LABEL[u]}
                      </option>
                    ))}
                  </select>
                </label>
                {d.unit === "money" && (
                  <label className="text-gray-700">
                    Currency{" "}
                    <input
                      aria-label={`Currency for ${c.name}`}
                      value={d.currency}
                      onChange={(e) => set(c.id, { currency: e.target.value })}
                      className="w-20 rounded border border-gray-300 p-2 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent"
                    />
                  </label>
                )}
                <label className="flex-1 text-gray-700">
                  Note{" "}
                  <input
                    aria-label={`Description for ${c.name}`}
                    value={d.description}
                    placeholder="optional"
                    onChange={(e) => set(c.id, { description: e.target.value })}
                    className="w-full rounded border border-gray-300 p-2 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent"
                  />
                </label>
              </div>

              {c.is_date_like && (
                <div className="mt-3 rounded border border-gray-200 bg-gray-50 p-3">
                  <p className="text-gray-700">
                    This column looks like a date (detected:{" "}
                    <span className="font-medium">{c.detected_date_format}</span>).
                  </p>
                  <label className="mt-2 flex items-center gap-2 text-gray-700">
                    <input
                      type="checkbox"
                      aria-label={`Treat ${c.name} as a date`}
                      checked={d.asDate}
                      onChange={(e) => set(c.id, { asDate: e.target.checked })}
                      className="h-4 w-4"
                    />
                    Treat this column as a date
                  </label>
                  {d.asDate && (
                    <label className="mt-2 block text-gray-700">
                      Date format{" "}
                      <select
                        aria-label={`Date format for ${c.name}`}
                        value={d.dateFormat}
                        onChange={(e) => set(c.id, { dateFormat: e.target.value })}
                        className="rounded border border-gray-300 p-2 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent"
                      >
                        <option value="">Choose…</option>
                        {DATE_FORMATS.map((f) => (
                          <option key={f.value} value={f.value}>
                            {f.label}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  {c.detected_date_format === "ambiguous" && d.asDate && !d.dateFormat && (
                    <p className="mt-1 text-amber-700">
                      This date is ambiguous — pick Day/Month or Month/Day before confirming.
                    </p>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>

      <section aria-labelledby="share-heading" className="mt-6 rounded border border-gray-200 p-4">
        <h2 id="share-heading" className="text-lg font-semibold text-accent">
          Share category names with the AI
        </h2>
        {eligible.length === 0 ? (
          <p className="mt-2 text-gray-600">
            None of your columns can share value names. Numbers, ID-like columns,
            contact details, and columns with too many or very long values are never shared.
          </p>
        ) : (
          <>
            <p className="mt-2 text-gray-600">
              These are the exact value names the AI would see — names only, never rows or
              numbers. Untick any column you would rather keep private.
            </p>
            <ul className="mt-3 space-y-3">
              {eligible.map((c) => (
                <li key={c.id} className="rounded border border-gray-200 bg-gray-50 p-3">
                  <label className="flex items-center gap-2 font-medium text-gray-800">
                    <input
                      type="checkbox"
                      aria-label={`Share ${c.name}`}
                      checked={share[c.id] ?? true}
                      onChange={(e) =>
                        setShare((s) => ({ ...s, [c.id]: e.target.checked }))
                      }
                      className="h-4 w-4"
                    />
                    Share {c.name}
                  </label>
                  <p className="mt-1 break-words text-gray-600">
                    {(c.category_values ?? []).join(", ")}
                  </p>
                </li>
              ))}
            </ul>
            <label className="mt-4 flex items-start gap-2 text-gray-700">
              <input
                type="checkbox"
                aria-label="Let the AI see category names"
                checked={shareCategoryValues}
                onChange={(e) => setShareCategoryValues(e.target.checked)}
                className="mt-1 h-4 w-4"
              />
              <span>
                Let the AI see category names in short text columns (like 'per Annum' or
                'Credit Card'). Names only, never rows or numbers.
              </span>
            </label>
          </>
        )}
      </section>

      {error && <p className="mt-3 text-red-700">{error}</p>}
      {needsDatePick && (
        <p className="mt-3 text-amber-700">
          Choose a format for each column you are treating as a date before confirming.
        </p>
      )}
      <button
        type="button"
        onClick={confirm}
        disabled={busy || needsDatePick}
        className="mt-4 rounded bg-accent px-5 py-3 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-60"
      >
        {busy ? "Confirming…" : "Confirm"}
      </button>
    </section>
  );
}
