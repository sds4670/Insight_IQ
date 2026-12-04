import { useState } from "react";
import { NavLink } from "react-router-dom";
import Icon from "./Icon";

const NAV = [
  { to: "/", label: "Home", icon: "home", end: true },
  { to: "/ask", label: "Ask", icon: "ask" },
  { to: "/datasets", label: "Datasets", icon: "datasets" },
  { to: "/dashboard", label: "Dashboards", icon: "dashboards" },
  { to: "/predictions", label: "Predictions", icon: "predictions" },
  { to: "/metrics", label: "Business definitions", icon: "definitions" },
];

export default function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  return (
    <nav
      aria-label="Main"
      className={`flex shrink-0 flex-col border-r border-gray-200 bg-white ${collapsed ? "w-16" : "w-60"}`}
    >
      <div className="flex items-center justify-between px-4 py-4">
        {!collapsed && (
          <span className="flex items-center gap-2 font-semibold text-gray-900">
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
          className="rounded p-1 text-gray-500 hover:bg-gray-100 focus:outline-none focus:ring-2 focus:ring-accent"
        >
          <Icon name="panel" size={18} />
        </button>
      </div>

      <ul className="mt-1 space-y-1 px-2">
        {NAV.map((item) => (
          <li key={item.to}>
            <NavLink
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-md px-3 py-2 focus:outline-none focus:ring-2 focus:ring-accent ${
                  isActive
                    ? "border-l-[3px] border-accent bg-emerald-50 pl-[9px] font-medium text-accent"
                    : "border-l-[3px] border-transparent pl-[9px] text-gray-700 hover:bg-gray-100"
                }`
              }
              title={item.label}
            >
              <Icon name={item.icon} size={20} />
              {!collapsed && <span>{item.label}</span>}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}
