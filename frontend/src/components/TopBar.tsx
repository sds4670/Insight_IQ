import { useState, type RefObject } from "react";
import { Link } from "react-router-dom";
import type { Project } from "../types";
import Icon from "./Icon";

export default function TopBar({
  projects,
  projectId,
  onSwitch,
  drawerOpen = false,
  onToggleDrawer = () => {},
  hamburgerRef,
}: {
  projects: Project[];
  projectId: number | null;
  onSwitch: (id: number) => void;
  drawerOpen?: boolean;
  onToggleDrawer?: () => void;
  hamburgerRef?: RefObject<HTMLButtonElement | null>;
}) {
  const [projOpen, setProjOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const current = projects.find((p) => p.id === projectId);

  return (
    <header className="flex items-center justify-between border-b border-gray-200 bg-white px-6 py-3">
      <div className="flex items-center gap-2">
      <button
        ref={hamburgerRef}
        type="button"
        aria-label="Open menu"
        aria-expanded={drawerOpen}
        aria-controls="app-sidebar"
        onClick={onToggleDrawer}
        className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg border border-gray-300 text-gray-800 hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent md:hidden"
      >
        <Icon name="menu" size={20} />
      </button>
      <div className="relative">
        <button
          type="button"
          aria-haspopup="menu"
          aria-expanded={projOpen}
          onClick={() => setProjOpen((o) => !o)}
          className="flex items-center gap-2 rounded-lg border border-gray-300 px-3 py-2 text-left hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent"
        >
          <Icon name="folder" size={18} className="text-gray-500" />
          <span className="leading-tight">
            <span className="block text-gray-500">Project</span>
            <span className="block font-medium text-gray-900">{current?.name ?? "—"}</span>
          </span>
          <Icon name="chevronDown" size={16} className="text-gray-500" />
        </button>
        {projOpen && projects.length > 0 && (
          <ul role="menu" className="absolute z-10 mt-1 w-56 rounded-lg border border-gray-200 bg-white py-1 shadow-lg">
            {projects.map((p) => (
              <li key={p.id}>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => { onSwitch(p.id); setProjOpen(false); }}
                  className={`block w-full px-3 py-2 text-left hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-accent ${
                    p.id === projectId ? "font-medium text-accent" : "text-gray-800"
                  }`}
                >
                  {p.name}
                </button>
              </li>
            ))}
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
          className="flex items-center gap-2 rounded-lg border border-gray-300 px-3 py-2 text-gray-800 hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-accent"
        >
          <Icon name="menu" size={18} />
          Menu
        </button>
        {menuOpen && (
          <ul role="menu" className="absolute right-0 z-10 mt-1 w-44 rounded-lg border border-gray-200 bg-white py-1 shadow-lg">
            <li>
              <Link
                to="/admin"
                role="menuitem"
                onClick={() => setMenuOpen(false)}
                className="block px-3 py-2 text-gray-800 hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-accent"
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
