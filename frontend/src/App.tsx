import { useEffect, useState } from "react";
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
import { SAMPLE_DATASET } from "./sample";
import type { Dataset, Project } from "./types";

export default function App() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState<number | null>(null);
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const navigate = useNavigate();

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
    <div className="flex h-screen w-full overflow-hidden bg-gray-50">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar projects={projects} projectId={projectId} onSwitch={setProjectId} />
        <main aria-label="Content" className="flex-1 overflow-y-auto bg-gray-50 p-6 md:p-8">
          <Routes>
            <Route path="/" element={<Home projectId={projectId} />} />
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
  );
}
