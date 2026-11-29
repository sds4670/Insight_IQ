import { useEffect, useState } from "react";
import { Link, Route, Routes, useNavigate } from "react-router-dom";
import { listProjects } from "./api";
import Admin from "./components/Admin";
import Ask from "./components/Ask";
import Catalog from "./components/Catalog";
import ChatPanel from "./components/ChatPanel";
import ConfirmScreen from "./components/ConfirmScreen";
import Home from "./components/Home";
import LeftPanel from "./components/LeftPanel";
import Metrics from "./components/Metrics";
import Predictions from "./components/Predictions";
import { SAMPLE_DATASET } from "./sample";
import type { Dataset } from "./types";

function Nav() {
  return (
    <nav aria-label="Main" className="mb-4 flex gap-4">
      <Link to="/" className="text-accent underline focus:outline-none focus:ring-2 focus:ring-accent">
        Home
      </Link>
      <Link to="/ask" className="text-accent underline focus:outline-none focus:ring-2 focus:ring-accent">
        Ask
      </Link>
      <Link to="/catalog" className="text-accent underline focus:outline-none focus:ring-2 focus:ring-accent">
        Catalog
      </Link>
      <Link to="/metrics" className="text-accent underline focus:outline-none focus:ring-2 focus:ring-accent">
        Metrics
      </Link>
      <Link to="/predictions" className="text-accent underline focus:outline-none focus:ring-2 focus:ring-accent">
        Predictions
      </Link>
    </nav>
  );
}

export default function App() {
  const [projectId, setProjectId] = useState<number | null>(null);
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const navigate = useNavigate();

  useEffect(() => {
    listProjects()
      .then((ps) => setProjectId((ps.find((p) => p.is_default) ?? ps[0])?.id ?? null))
      .catch(() => setProjectId(null));
  }, []);

  return (
    <div className="flex h-screen w-full overflow-hidden">
      <LeftPanel
        projectId={projectId}
        onUploaded={(d) => {
          setDataset(d);
          navigate("/confirm");
        }}
      />
      <ChatPanel>
        <Nav />
        <Routes>
          <Route path="/" element={<Home />} />
          <Route
            path="/confirm"
            element={
              <ConfirmScreen
                dataset={dataset ?? SAMPLE_DATASET}
                onConfirmed={() => navigate("/catalog")}
              />
            }
          />
          <Route path="/catalog" element={<Catalog projectId={projectId} />} />
          <Route path="/ask" element={<Ask projectId={projectId} />} />
          <Route path="/metrics" element={<Metrics projectId={projectId} />} />
          <Route path="/predictions" element={<Predictions projectId={projectId} />} />
          <Route path="/admin" element={<Admin />} />
        </Routes>
      </ChatPanel>
    </div>
  );
}
