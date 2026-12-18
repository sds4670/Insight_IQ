import { useState, type RefObject } from "react";
import { Link } from "react-router-dom";
import { createProject, friendlyError, setProjectCurrency } from "../api";
import type { Project } from "../types";
import Icon from "./Icon";

// Kept in sync by hand with the backend's app.fx.SUPPORTED list.
const CURRENCIES = ["GBP", "USD", "EUR", "JPY"];

export default function TopBar({
  projects,
  projectId,
  onSwitch,
  onCreated = () => {},
  drawerOpen = false,
  onToggleDrawer = () => {},
  hamburgerRef,
}: {
  projects: Project[];
  projectId: number | null;
  onSwitch: (id: number) => void;
  onCreated?: (p: Project) => void;
  drawerOpen?: boolean;
  onToggleDrawer?: () => void;
  hamburgerRef?: RefObject<HTMLButtonElement | null>;
}) {
  const [projOpen, setProjOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [currencyOpen, setCurrencyOpen] = useState(false);
  const [savingCurrency, setSavingCurrency] = useState(false);
  const [currencyError, setCurrencyError] = useState("");
  const [newName, setNewName] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");
  const current = projects.find((p) => p.id === projectId);

  // CURRENCY-1: the backend already applies this project's display currency to every
  // money value it returns (Ask, charts, dashboard, predictions) -- picking a new one
  // here just saves the choice, then reloads so the page the owner is on re-fetches
  // with the new currency already applied server-side.
  async function changeCurrency(code: string | null) {
    if (projectId == null) return;
    setSavingCurrency(true); setCurrencyError("");
    try {
      await setProjectCurrency(projectId, code);
      window.location.reload();
    } catch (e) {
      setCurrencyError(friendlyError(e));
      setSavingCurrency(false);
    }
  }

  async function addProject() {
    if (!newName.trim()) return;
    setCreating(true); setCreateError("");
    try {
      const p = await createProject(newName.trim());
      setNewName("");
      onCreated(p);
      setProjOpen(false);
    } catch (e) {
      setCreateError(friendlyError(e));
    } finally {
      setCreating(false);
    }
  }

  return (
    <header className="flex items-center justify-between border-b border-hairline bg-surface-card px-6 py-2.5">
      <div className="flex items-center gap-2">
      <button
        ref={hamburgerRef}
        type="button"
        aria-label="Open menu"
        aria-expanded={drawerOpen}
        aria-controls="app-sidebar"
        onClick={onToggleDrawer}
        className="inline-flex min-h-[44px] min-w-11 items-center justify-center rounded-lg border border-hairline text-ink-primary hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent md:hidden"
      >
        <Icon name="menu" size={20} />
      </button>
      <div className="relative">
        <button
          type="button"
          aria-haspopup="menu"
          aria-expanded={projOpen}
          onClick={() => setProjOpen((o) => !o)}
          className="flex items-center gap-2 rounded-lg border border-hairline px-3 py-2 text-left hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent"
        >
          <Icon name="folder" size={18} className="text-ink-secondary" />
          <span className="leading-tight">
            <span className="block text-ink-secondary">Project</span>
            <span className="block font-medium text-ink-primary">{current?.name ?? "—"}</span>
          </span>
          <Icon name="chevronDown" size={16} className="text-ink-secondary" />
        </button>
        {projOpen && (
          <div role="menu" className="absolute z-10 mt-1 w-56 rounded-lg border border-hairline bg-surface-card py-1 shadow-subtle">
            {projects.length > 0 && (
              <ul>
                {projects.map((p) => (
                  <li key={p.id}>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => { onSwitch(p.id); setProjOpen(false); }}
                      className={`block w-full px-3 py-2 text-left hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-accent ${
                        p.id === projectId ? "font-medium text-accent" : "text-ink-primary"
                      }`}
                    >
                      {p.name}
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <form
              className="flex gap-1 border-t border-hairline p-2"
              onSubmit={(e) => { e.preventDefault(); addProject(); }}
            >
              <label htmlFor="new-project-name" className="sr-only">New project name</label>
              <input id="new-project-name" value={newName} onChange={(e) => setNewName(e.target.value)}
                placeholder="New project…"
                className="min-h-[44px] min-w-0 flex-1 rounded border border-hairline px-2 py-1 text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent md:min-h-0" />
              <button type="submit" disabled={creating || !newName.trim()}
                className="min-h-[44px] shrink-0 rounded bg-accent px-2 py-1 text-white hover:bg-accent-hover focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50 md:min-h-0">
                Add
              </button>
            </form>
            {createError && <p role="alert" className="px-2 pb-1 text-red-700">{createError}</p>}
          </div>
        )}
      </div>

      <div className="relative">
        <button
          type="button"
          aria-haspopup="menu"
          aria-expanded={currencyOpen}
          disabled={savingCurrency}
          onClick={() => setCurrencyOpen((o) => !o)}
          className="flex items-center gap-2 rounded-lg border border-hairline px-3 py-2 text-left hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50"
        >
          <span className="leading-tight">
            <span className="block text-ink-secondary">Currency</span>
            <span className="block font-medium text-ink-primary">
              {savingCurrency ? "Saving…" : current?.display_currency ?? "Original"}
            </span>
          </span>
          <Icon name="chevronDown" size={16} className="text-ink-secondary" />
        </button>
        {currencyOpen && (
          <ul role="menu" className="absolute z-10 mt-1 w-48 rounded-lg border border-hairline bg-surface-card py-1 shadow-subtle">
            <li>
              <button type="button" role="menuitem"
                onClick={() => { setCurrencyOpen(false); changeCurrency(null); }}
                className={`block w-full px-3 py-2 text-left hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-accent ${
                  !current?.display_currency ? "font-medium text-accent" : "text-ink-primary"
                }`}>
                Original (each value's own currency)
              </button>
            </li>
            {CURRENCIES.map((code) => (
              <li key={code}>
                <button type="button" role="menuitem"
                  onClick={() => { setCurrencyOpen(false); changeCurrency(code); }}
                  className={`block w-full px-3 py-2 text-left hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-accent ${
                    current?.display_currency === code ? "font-medium text-accent" : "text-ink-primary"
                  }`}>
                  {code}
                </button>
              </li>
            ))}
            {currencyError && <p role="alert" className="px-2 pb-1 pt-2 text-red-700">{currencyError}</p>}
          </ul>
        )}
      </div>
      </div>

      <div className="relative">
        <button
          type="button"
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((o) => !o)}
          className="flex items-center gap-2 rounded-lg border border-hairline px-3 py-2 text-ink-primary hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent"
        >
          <Icon name="menu" size={18} />
          Menu
        </button>
        {menuOpen && (
          <ul role="menu" className="absolute right-0 z-10 mt-1 w-44 rounded-lg border border-hairline bg-surface-card py-1 shadow-subtle">
            <li>
              <Link
                to="/admin"
                role="menuitem"
                onClick={() => setMenuOpen(false)}
                className="block px-3 py-2 text-ink-primary hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-accent"
              >
                Admin
              </Link>
            </li>
          </ul>
        )}
      </div>
    </header>
  );
}
