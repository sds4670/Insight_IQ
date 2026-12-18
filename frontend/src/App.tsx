import { useEffect, useRef, useState } from "react";
import { Route, Routes, useNavigate } from "react-router-dom";
import { listProjects } from "./api";
import Admin from "./components/Admin";
import Ask from "./components/Ask";
import ChartsPage from "./components/Charts";
import ConfirmScreen from "./components/ConfirmScreen";
import DashboardPage from "./components/Dashboard";
import DatasetsPage from "./components/Datasets";
import Home from "./components/Home";
import Metrics from "./components/Metrics";
import Predictions from "./components/Predictions";
import Sidebar from "./components/Sidebar";
import TopBar from "./components/TopBar";
import { ToastProvider } from "./components/ui";
import { SAMPLE_DATASET } from "./sample";
import type { Dataset, Project } from "./types";

function useIsMobile(): boolean {
  const [m, setM] = useState(() =>
    typeof window !== "undefined" && window.matchMedia
      ? window.matchMedia("(max-width: 767px)").matches : false);
  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(max-width: 767px)");
    const h = () => setM(mq.matches);
    mq.addEventListener("change", h);
    return () => mq.removeEventListener("change", h);
  }, []);
  return m;
}

export default function App() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState<number | null>(null);
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const hamburgerRef = useRef<HTMLButtonElement>(null);
  const isMobile = useIsMobile();
  const modal = isMobile && drawerOpen;
  const navigate = useNavigate();

  useEffect(() => { if (!isMobile) setDrawerOpen(false); }, [isMobile]);

  useEffect(() => {
    listProjects()
      .then((ps) => {
        setProjects(ps);
        setProjectId((ps.find((p) => p.is_default) ?? ps[0])?.id ?? null);
      })
      .catch(() => {
        setProjects([]);
        setProjectId(null);
      });
  }, []);

  const onUploaded = (d: Dataset) => {
    setDataset(d);
    navigate("/confirm");
  };

  return (
    <ToastProvider>
    <div className="flex h-screen w-full bg-surface-page">
      <Sidebar open={drawerOpen} isMobile={isMobile}
        onClose={() => setDrawerOpen(false)} returnFocusRef={hamburgerRef} />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar projects={projects} projectId={projectId} onSwitch={setProjectId}
          onCreated={(p) => { setProjects((ps) => [...ps, p]); setProjectId(p.id); }}
          drawerOpen={drawerOpen} onToggleDrawer={() => setDrawerOpen((o) => !o)}
          hamburgerRef={hamburgerRef} />
        <main aria-label="Content" inert={modal || undefined}
          className="flex-1 overflow-y-auto bg-surface-page p-6 md:p-8">
          <Routes>
            <Route path="/" element={<Home projectId={projectId} onUploaded={onUploaded} />} />
            <Route
              path="/confirm"
              element={
                <ConfirmScreen
                  dataset={dataset ?? SAMPLE_DATASET}
                  onConfirmed={() => navigate("/datasets")}
                />
              }
            />
            <Route path="/datasets" element={<DatasetsPage projectId={projectId} onUploaded={onUploaded} />} />
            <Route path="/ask" element={<Ask projectId={projectId} />} />
            <Route path="/dashboard" element={<DashboardPage projectId={projectId} />} />
            <Route path="/charts" element={<ChartsPage projectId={projectId} />} />
            <Route path="/predictions" element={<Predictions projectId={projectId} />} />
            <Route path="/metrics" element={<Metrics projectId={projectId} />} />
            <Route path="/admin" element={<Admin />} />
          </Routes>
        </main>
      </div>
    </div>
    </ToastProvider>
  );
}
