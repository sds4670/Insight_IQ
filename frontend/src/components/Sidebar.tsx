import { useEffect, useRef, useState, type RefObject } from "react";
import { NavLink } from "react-router-dom";
import Icon from "./Icon";

// UI-3a: grouped nav with section labels (Home stands alone; the rest group under two
// labels). Groups are presentation only -- routes/behaviour are unchanged from UI-2.
const NAV_GROUPS: { label: string | null; items: { to: string; label: string; icon: string; end?: boolean }[] }[] = [
  { label: null, items: [{ to: "/", label: "Home", icon: "home", end: true }] },
  {
    label: "Workspace",
    items: [
      { to: "/ask", label: "Ask", icon: "ask" },
      { to: "/datasets", label: "Datasets", icon: "datasets" },
    ],
  },
  {
    label: "Analyze",
    items: [
      { to: "/dashboard", label: "Dashboards", icon: "dashboards" },
      { to: "/predictions", label: "Predictions", icon: "predictions" },
      { to: "/metrics", label: "Business definitions", icon: "definitions" },
    ],
  },
];

export default function Sidebar({
  open = false, isMobile = false, onClose = () => {}, returnFocusRef,
}: {
  open?: boolean; isMobile?: boolean; onClose?: () => void;
  returnFocusRef?: RefObject<HTMLButtonElement | null>;
} = {}) {
  const [collapsed, setCollapsed] = useState(false);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const modal = isMobile && open;
  const prevModal = useRef(false);

  useEffect(() => {
    if (modal && !prevModal.current) closeBtnRef.current?.focus();          // focus into drawer
    else if (!modal && prevModal.current) returnFocusRef?.current?.focus(); // return to hamburger
    prevModal.current = modal;
  }, [modal, returnFocusRef]);

  const common = "flex flex-col border-r border-hairline bg-surface-card";
  const cls = isMobile
    ? `${common} fixed inset-y-0 left-0 z-40 w-60 transition-transform duration-200 ${open ? "translate-x-0 shadow-xl" : "-translate-x-full"}`
    : `${common} shrink-0 ${collapsed ? "w-16" : "w-60"}`;

  return (
    <>
      {modal && (
        <div aria-hidden="true" onClick={onClose}
          className="fixed inset-0 z-30 bg-black/30 md:hidden" />
      )}
      <nav
        id="app-sidebar"
        aria-label="Main"
        role={modal ? "dialog" : undefined}
        aria-modal={modal ? true : undefined}
        inert={isMobile && !open ? true : undefined}
        onKeyDown={(e) => { if (e.key === "Escape" && modal) onClose(); }}
        className={cls}
      >
        <div className="flex items-center justify-between px-4 py-4">
          {(!collapsed || isMobile) && (
            <span className="flex items-center gap-2 font-semibold text-ink-primary">
              <span className="flex h-7 w-7 items-center justify-center rounded-md bg-accent text-white">
                <Icon name="logo" size={18} />
              </span>
              Insight<span className="text-accent">IQ</span>
            </span>
          )}
          <button
            type="button"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setCollapsed((c) => !c)}
            className="hidden rounded p-1 text-ink-secondary hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-accent md:inline-flex"
          >
            <Icon name="panel" size={18} />
          </button>
          <button
            ref={closeBtnRef}
            type="button"
            aria-label="Close menu"
            onClick={onClose}
            className="inline-flex min-h-[44px] min-w-11 items-center justify-center rounded p-1 text-ink-secondary hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-accent md:hidden"
          >
            <Icon name="panel" size={20} />
          </button>
        </div>

        <div className="mt-1 flex flex-col gap-3 px-2">
          {NAV_GROUPS.map((group, gi) => (
            <div key={gi}>
              {group.label && (!collapsed || isMobile) && (
                <p className="px-3 pb-1 pt-2 text-body font-medium uppercase tracking-wide text-ink-secondary">
                  {group.label}
                </p>
              )}
              <ul className="space-y-1">
                {group.items.map((item) => (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      end={item.end}
                      onClick={() => { if (isMobile) onClose(); }}
                      className={({ isActive }) =>
                        `flex min-h-[40px] items-center gap-3 rounded-md px-3 py-2 focus:outline-none focus:ring-2 focus:ring-accent ${
                          isActive
                            ? "border-l-[3px] border-accent bg-emerald-50 pl-[9px] font-medium text-accent"
                            : "border-l-[3px] border-transparent pl-[9px] text-ink-secondary hover:bg-gray-100"
                        }`
                      }
                      title={item.label}
                    >
                      <Icon name={item.icon} size={20} />
                      {(!collapsed || isMobile) && <span>{item.label}</span>}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </nav>
    </>
  );
}
