// Shared UI primitives for the UI-3b page restyle (Button/Card/Badge/EmptyState/Skeleton/Toast).
// No new dependency; all styling via the UI-3a design tokens (tailwind.config.js / index.css).
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import Icon from "./Icon";

// ---------- Button ----------
type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";

const BUTTON_BASE =
  "inline-flex min-h-[44px] items-center justify-center gap-2 rounded-control px-4 py-2 " +
  "font-medium transition-colors focus:outline-none focus:ring-2 focus:ring-accent " +
  "disabled:cursor-not-allowed disabled:opacity-50 md:min-h-[40px]";

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  primary: "bg-accent text-white hover:bg-accent-hover",
  secondary: "border border-hairline bg-surface-card text-ink-primary hover:border-accent hover:text-accent",
  ghost: "text-ink-secondary hover:bg-surface-page hover:text-ink-primary",
  danger: "border border-red-300 text-red-700 hover:bg-red-50",
};

export function Button({
  variant = "primary", className = "", ...rest
}: { variant?: ButtonVariant } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type={rest.type ?? "button"} className={`${BUTTON_BASE} ${BUTTON_VARIANTS[variant]} ${className}`} {...rest} />;
}

// ---------- Card ----------
export function Card({ className = "", children }: { className?: string; children: ReactNode }) {
  return (
    <div className={`rounded-card border border-hairline bg-surface-card p-4 shadow-subtle ${className}`}>
      {children}
    </div>
  );
}

// ---------- Badge / Chip ----------
type BadgeTone = "neutral" | "success" | "warning" | "danger" | "accent";

const BADGE_TONES: Record<BadgeTone, string> = {
  neutral: "bg-surface-page text-ink-secondary",
  success: "bg-emerald-50 text-accent",
  warning: "bg-amber-50 text-amber-700",
  danger: "bg-red-50 text-red-700",
  accent: "border border-accent text-accent",
};

export function Badge({ tone = "neutral", children }: { tone?: BadgeTone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-caption font-medium ${BADGE_TONES[tone]}`}>
      {children}
    </span>
  );
}

export function Chip({
  active = false, onClick, children, className = "",
}: { active?: boolean; onClick?: () => void; children: ReactNode; className?: string }) {
  return (
    <button type="button" onClick={onClick}
      className={`min-h-[44px] truncate rounded-control border px-3 py-2 text-body transition-colors focus:outline-none focus:ring-2 focus:ring-accent md:min-h-[40px] ${
        active ? "border-accent bg-emerald-50 text-accent" : "border-hairline bg-surface-card text-ink-secondary hover:border-accent hover:text-accent"
      } ${className}`}>
      {children}
    </button>
  );
}

// ---------- EmptyState ----------
export function EmptyState({
  icon, title, action,
}: { icon: string; title: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-card border border-dashed border-hairline bg-surface-card px-6 py-10 text-center">
      <Icon name={icon} size={28} className="text-ink-secondary" />
      <p className="text-body text-ink-secondary">{title}</p>
      {action}
    </div>
  );
}

// ---------- Skeleton ----------
export function Skeleton({ className = "" }: { className?: string }) {
  return <div role="status" aria-label="Loading" className={`animate-pulse rounded bg-surface-page ${className}`} />;
}

export function SkeletonLines({ lines = 3 }: { lines?: number }) {
  return (
    <div className="space-y-2" role="status" aria-label="Loading">
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton key={i} className={`h-4 ${i === lines - 1 ? "w-2/3" : "w-full"}`} />
      ))}
    </div>
  );
}

// ---------- Toast ----------
type ToastKind = "success" | "error";
type ToastItem = { id: number; kind: ToastKind; message: string };

const ToastCtx = createContext<((kind: ToastKind, message: string) => void) | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const nextId = useRef(1);

  const show = useCallback((kind: ToastKind, message: string) => {
    const id = nextId.current++;
    setToasts((t) => [...t, { id, kind, message }]);
  }, []);

  useEffect(() => {
    if (toasts.length === 0) return;
    const timers = toasts.map((t) => setTimeout(() => {
      setToasts((cur) => cur.filter((x) => x.id !== t.id));
    }, 4000));
    return () => timers.forEach(clearTimeout);
  }, [toasts]);

  return (
    <ToastCtx.Provider value={show}>
      {children}
      <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id}
            className={`flex items-center gap-2 rounded-control px-4 py-2.5 shadow-subtle ${
              t.kind === "success" ? "bg-accent text-white" : "bg-red-600 text-white"
            }`}>
            <span className="text-body">{t.message}</span>
            <button type="button" aria-label="Dismiss"
              onClick={() => setToasts((cur) => cur.filter((x) => x.id !== t.id))}
              className="ml-1 shrink-0 rounded focus:outline-none focus:ring-2 focus:ring-white">
              <Icon name="x" size={14} />
            </button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastCtx);
  if (!ctx) throw new Error("useToast must be used within a ToastProvider");
  return ctx;
}

// ---------- Tabs (full ARIA tabs pattern: arrow-key navigable, aria-selected) ----------
export function Tabs({
  tabs, active, onChange,
}: { tabs: readonly { id: string; label: string }[]; active: string; onChange: (id: string) => void }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});

  function onKeyDown(e: React.KeyboardEvent, i: number) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const next = e.key === "ArrowRight" ? (i + 1) % tabs.length : (i - 1 + tabs.length) % tabs.length;
    const id = tabs[next].id;
    onChange(id);
    refs.current[id]?.focus();
  }

  return (
    <div role="tablist" aria-label="Dataset sections" className="flex gap-1 overflow-x-auto border-b border-hairline">
      {tabs.map((t, i) => (
        <button key={t.id} ref={(el) => { refs.current[t.id] = el; }}
          role="tab" id={`tab-${t.id}`} aria-selected={active === t.id} aria-controls={`tabpanel-${t.id}`}
          tabIndex={active === t.id ? 0 : -1}
          onClick={() => onChange(t.id)} onKeyDown={(e) => onKeyDown(e, i)}
          className={`min-h-[44px] shrink-0 border-b-2 px-3 py-2 text-body font-medium transition-colors focus:outline-none focus:ring-2 focus:ring-accent md:min-h-[40px] ${
            active === t.id ? "border-accent text-accent" : "border-transparent text-ink-secondary hover:text-ink-primary"
          }`}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function TabPanel({ id, active, children }: { id: string; active: boolean; children: ReactNode }) {
  if (!active) return null;
  return <div role="tabpanel" id={`tabpanel-${id}`} aria-labelledby={`tab-${id}`}>{children}</div>;
}

// ---------- SidePanel (used for the Business definitions add/edit panel) ----------
// Minimal focus handling: focuses the panel on open, returns focus to the element that
// opened it on close (no full focus trap -- matches this codebase's existing dialogs).
export function SidePanel({
  open, onClose, title, children,
}: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  const panelRef = useRef<HTMLDivElement>(null);
  const openerRef = useRef<Element | null>(null);

  useEffect(() => {
    if (open) {
      openerRef.current = document.activeElement;
      panelRef.current?.focus();
    } else if (openerRef.current instanceof HTMLElement) {
      openerRef.current.focus();
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-30 flex justify-end bg-black/30 p-0 sm:p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={panelRef}
        onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full max-w-md flex-col overflow-y-auto rounded-l-card bg-surface-card p-5 shadow-subtle focus:outline-none sm:h-auto sm:max-h-[90vh] sm:rounded-card">
        <div className="flex items-center justify-between">
          <h2 className="text-card-title font-semibold text-ink-primary">{title}</h2>
          <button type="button" aria-label="Close" onClick={onClose}
            className="rounded-control p-1.5 text-ink-secondary hover:bg-surface-page hover:text-ink-primary focus:outline-none focus:ring-2 focus:ring-accent">
            <Icon name="x" size={18} />
          </button>
        </div>
        <div className="mt-4">{children}</div>
      </div>
    </div>
  );
}
