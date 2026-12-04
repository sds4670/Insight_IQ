import { useRef, useState } from "react";
import { uploadDataset } from "../api";
import type { Dataset } from "../types";

export default function LeftPanel({
  projectId,
  onUploaded,
}: {
  projectId: number | null;
  onUploaded?: (d: Dataset) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onPick(file: File) {
    if (projectId == null) return;
    setBusy(true);
    setError(null);
    try {
      const res = await uploadDataset(projectId, file);
      if ("needs_sheet" in res) {
        setError("This Excel file has multiple sheets — import it from the Datasets page to pick one.");
        return;
      }
      onUploaded?.(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed.");
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  return (
    <aside aria-label="Datasets" className="w-64 shrink-0 border-r border-gray-200 bg-gray-50 p-4">
      <h2 className="text-sm font-semibold text-gray-700">Datasets</h2>
      <label
        htmlFor="file"
        className="mt-3 block w-full cursor-pointer rounded border border-dashed border-gray-300 p-4 text-center text-gray-600 hover:border-accent focus-within:ring-2 focus-within:ring-accent"
      >
        {busy ? "Uploading…" : "Add a CSV or Excel file"}
      </label>
      <input
        id="file"
        ref={inputRef}
        type="file"
        accept=".csv,text/csv,.xlsx"
        className="sr-only"
        onChange={(e) => e.target.files?.[0] && onPick(e.target.files[0])}
      />
      {error && <p className="mt-2 text-red-700">{error}</p>}
    </aside>
  );
}
