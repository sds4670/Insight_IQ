import { useEffect, useState } from "react";
import { editColumn, getDataset, listDatasets } from "../api";
import type { Dataset, Unit } from "../types";

export default function Catalog({ projectId }: { projectId: number | null }) {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [open, setOpen] = useState<Dataset | null>(null);

  useEffect(() => {
    if (projectId != null) listDatasets(projectId).then(setDatasets).catch(() => setDatasets([]));
  }, [projectId]);

  async function refresh(id: number) {
    setOpen(await getDataset(id));
  }

  async function save(colId: number, description: string, unit: Unit) {
    await editColumn(colId, { description, unit });
    if (open) refresh(open.id);
  }

  return (
    <section className="max-w-3xl">
      <h1 className="text-xl font-semibold text-accent">Your datasets</h1>
      {datasets.length === 0 && <p className="mt-2 text-gray-600">No datasets yet.</p>}
      <ul className="mt-3 space-y-1">
        {datasets.map((d) => (
          <li key={d.id}>
            <button
              type="button"
              onClick={() => refresh(d.id)}
              className="text-accent underline focus:outline-none focus:ring-2 focus:ring-accent"
            >
              {d.name} ({d.row_count} rows)
            </button>
          </li>
        ))}
      </ul>

      {open && (
        <table className="mt-4 w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-gray-300">
              <th className="p-2">Column</th>
              <th className="p-2">Unit</th>
              <th className="p-2">Note</th>
              <th className="p-2">Save</th>
            </tr>
          </thead>
          <tbody>
            {open.columns.map((c) => (
              <CatalogRow key={c.id} name={c.name} unit={c.unit} description={c.description}
                onSave={(desc, unit) => save(c.id, desc, unit)} />
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function CatalogRow({
  name, unit, description, onSave,
}: {
  name: string; unit: Unit; description: string;
  onSave: (description: string, unit: Unit) => void;
}) {
  const [u, setU] = useState<Unit>(unit);
  const [d, setD] = useState(description);
  return (
    <tr className="border-b border-gray-200">
      <td className="p-2 font-medium">{name}</td>
      <td className="p-2">
        <select aria-label={`Unit for ${name}`} value={u} onChange={(e) => setU(e.target.value as Unit)}
          className="rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent">
          <option value="money">money</option>
          <option value="percent">percent</option>
          <option value="count">count</option>
          <option value="none">none</option>
        </select>
      </td>
      <td className="p-2">
        <input aria-label={`Note for ${name}`} value={d} onChange={(e) => setD(e.target.value)}
          className="w-full rounded border border-gray-300 p-1 focus:ring-2 focus:ring-accent" />
      </td>
      <td className="p-2">
        <button type="button" onClick={() => onSave(d, u)}
          className="rounded bg-accent px-3 py-1 text-white hover:bg-accent-hover focus:ring-2 focus:ring-accent">
          Save
        </button>
      </td>
    </tr>
  );
}
