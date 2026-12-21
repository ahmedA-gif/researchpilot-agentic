import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  NavLink,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { ChevronDown, CircleHelp, Menu, Plus, Search, X } from "lucide-react";
import { Studio, Theme, MapExplorer } from "./Studio";
import { GuestRoom } from "./Rooms";
import { api, ApiError } from "./api";
import type { Artifact, Project, Snapshot } from "./types";
import { Empty, Loading } from "./ui";
import { activeRun, errorMessage } from "./utils";
import { WorkspaceContext } from "./workspace";
import type { ModalName } from "./workspace";
import { Overview } from "./views/Overview";
import { Library } from "./views/Library";
import { EvidencePage } from "./views/EvidencePage";
import { Gaps } from "./views/Gaps";
import { Investigations } from "./views/Investigations";
import { Reports } from "./views/Reports";
import { Resources } from "./views/Resources";
import { Settings } from "./views/Settings";
import { ProjectModal } from "./dialogs/ProjectModal";
import { WorkspaceModal } from "./dialogs/WorkspaceModal";
import { EvidenceModal } from "./dialogs/EvidenceModal";
import { Login } from "./dialogs/Login";

const groups = [
  [
    "Workspace",
    [
      ["/", "Overview"],
      ["/library", "Research Library"],
      ["/reader", "Intelligent Reader"],
      ["/evidence", "Knowledge Map"],
      ["/investigations", "Investigations"],
    ],
  ],
  [
    "Intelligence",
    [
      ["/gaps", "Research Gaps"],
      ["/novelty", "Novelty Analysis"],
      ["/contradictions", "Contradictions"],
      ["/monitor", "Literature Monitor"],
      ["/twin", "Research Twin"],
    ],
  ],
  [
    "Research studio",
    [
      ["/experiments", "Experiments"],
      ["/review", "Peer Review"],
      ["/manuscripts", "Manuscripts"],
      ["/reports", "Reports"],
      ["/resources", "Resources"],
    ],
  ],
  [
    "Collaboration",
    [
      ["/team", "Research Team"],
      ["/collections", "Shared Collections"],
      ["/requests", "Review Requests"],
    ],
  ],
  [
    "System",
    [
      ["/activity", "Agent Activity"],
      ["/simulation", "Agent Simulation"],
      ["/usage", "Usage & Costs"],
      ["/settings", "Settings"],
    ],
  ],
] as const;
const nav = groups.flatMap(([, items]) =>
  items.map(([to, name]) => ({ to, name })),
);

export default function App() {
  if (window.location.pathname === "/room") return <GuestRoom />;
  return <WorkspaceApp />;
}

function WorkspaceApp() {
  const cache = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();
  const [selected, setSelected] = useState(
    () => localStorage.getItem("researchpilot.project.v1") || "",
  );
  const [modal, setModal] = useState<ModalName>(null);
  const [claim, setClaim] = useState<Artifact | null>(null);
  const [toast, setToast] = useState("");
  const [mobile, setMobile] = useState(false);
  const auth = useQuery({
    queryKey: ["session"],
    queryFn: () =>
      api<{ authenticated: boolean; local_development: boolean }>(
        "/auth/session",
      ),
    retry: false,
  });
  const projects = useQuery({
    queryKey: ["projects"],
    queryFn: () => api<Project[]>("/projects"),
    enabled: auth.data?.authenticated === true,
    retry: false,
  });
  const projectId = projects.data?.some((p) => p.id === selected)
    ? selected
    : projects.data?.[0]?.id || "";
  const workspace = useQuery({
    queryKey: ["snapshot", projectId],
    queryFn: () => api<Snapshot>(`/projects/${projectId}/snapshot`),
    enabled: !!projectId,
    refetchInterval: (query) =>
      query.state.data?.runs.some(activeRun) ? 3000 : 20000,
    retry: false,
  });
  useEffect(() => {
    if (!import.meta.env.VITE_HOSTED || !workspace.data?.runs.some(activeRun)) return;
    // A lease prevents two open tabs from processing the same run.
    let disposed = false;
    let timer: number;
    async function dispatch() {
      try {
        await fetch("/api/v1/hosted-worker", {method:"POST", headers:{"X-Requested-With":"ResearchPilot"}});
      } catch { /* retry after lease expiry on network interruption */ }
      if(!disposed) timer=window.setTimeout(dispatch,15000);
    }
    void dispatch();
    return ()=>{disposed=true;window.clearTimeout(timer)};
  }, [workspace.data?.runs.some(activeRun),projectId]);
  const closeModal = useCallback(() => setModal(null), []);
  const closeClaim = useCallback(() => setClaim(null), []);
  const notify = useCallback((message: string) => setToast(message), []);
  const refresh = useCallback(() => {
    void cache.invalidateQueries({ queryKey: ["snapshot"] });
    void cache.invalidateQueries({ queryKey: ["projects"] });
  }, [cache]);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(""), 6500);
    return () => clearTimeout(timer);
  }, [toast]);
  useEffect(() => {
    setMobile(false);
  }, [location.pathname]);
  const choose = (id: string) => {
    setSelected(id);
    localStorage.setItem("researchpilot.project.v1", id);
  };
  const pageName =
    nav.find((item) => item.to === location.pathname)?.name ||
    "Workspace settings";
  if (auth.isPending)
    return (
      <div className="app-loading">
        <div className="wordmark">ResearchPilot</div>
        <Loading />
      </div>
    );
  if (auth.isError)
    return (
      <div className="app-loading">
        <h1>Let’s reconnect your workspace.</h1>
        <p>{errorMessage(auth.error)}</p>
        <button className="button primary" onClick={() => auth.refetch()}>
          Try again
        </button>
      </div>
    );
  if (
    !auth.data?.authenticated ||
    (projects.error instanceof ApiError && projects.error.status === 401)
  )
    return (
      <Login
        onSuccess={() => {
          void cache.invalidateQueries();
        }}
      />
    );
  return (
    <div className="app-shell">
      {mobile && (
        <button
          className="sidebar-scrim"
          aria-label="Close navigation"
          onClick={() => setMobile(false)}
        />
      )}
      <aside className={`sidebar ${mobile ? "open" : ""}`}>
        <a href="/" className="wordmark">
          ResearchPilot
        </a>
        <div className="project-selector">
          <label htmlFor="project-select">WORKSPACE</label>
          <div>
            <select
              id="project-select"
              value={projectId}
              onChange={(e) => choose(e.target.value)}
            >
              {projects.data?.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
            <ChevronDown size={14} />
          </div>
          <button onClick={() => setModal("project")}>
            <Plus size={13} />
            New project
          </button>
        </div>
        <nav aria-label="Main navigation">
          {groups.map(([group, items]) => (
            <div className="nav-group" key={group}>
              <div className="nav-caption">{group}</div>
              {items.map(([to, name]) => (
                <NavLink key={to} to={to} end={to === "/"} className="nav-link">
                  {name}
                  {to === "/library" && workspace.data && (
                    <span className="nav-count">
                      {workspace.data.documents.length}
                    </span>
                  )}
                  {to === "/investigations" &&
                    workspace.data?.runs.some(activeRun) && (
                      <i className="live-dot" />
                    )}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumb">
            <button
              className="icon-button mobile-menu"
              aria-label="Open navigation"
              onClick={() => setMobile(true)}
            >
              <Menu size={20} />
            </button>
            <span>Workspace</span>
            <span className="breadcrumb-slash">/</span>
            <strong>{pageName}</strong>
          </div>
          <div className="topbar-actions">
            <Theme />
            <button
              className="topbar-search"
              onClick={() => setModal("search")}
              disabled={!projectId}
            >
              <Search size={16} />
              <span>Find literature</span>
              <span className="keycap">↗</span>
            </button>
            <div className="top-divider" />
            <button
              className="icon-button"
              aria-label="Help and settings"
              onClick={() => navigate("/settings")}
            >
              <CircleHelp size={18} />
            </button>
          </div>
        </header>
        <main id="main-content">
          {projects.isPending || (projectId && workspace.isPending) ? (
            <Loading />
          ) : projects.isError || workspace.isError ? (
            <Empty
              title="The workspace needs a moment"
              action={
                <button className="button" onClick={refresh}>
                  Try again
                </button>
              }
            >
              {errorMessage(projects.error || workspace.error)}
            </Empty>
          ) : workspace.data ? (
            <WorkspaceContext.Provider
              value={{
                snapshot: workspace.data,
                projectId,
                refresh,
                notify,
                openModal: setModal,
                inspectClaim: setClaim,
              }}
            >
              <Routes key={projectId}>
                <Route path="/" element={<Overview />} />
                <Route path="/library" element={<Library />} />
                <Route
                  path="/evidence"
                  element={
                    <>
                      <MapExplorer />
                      <EvidencePage />
                    </>
                  }
                />
                <Route path="/gaps" element={<Gaps />} />
                <Route path="/investigations" element={<Investigations />} />
                <Route path="/reports" element={<Reports />} />
                <Route path="/resources" element={<Resources />} />
                <Route path="/settings" element={<Settings />} />
                {nav
                  .filter(
                    (item) =>
                      ![
                        "/",
                        "/library",
                        "/evidence",
                        "/investigations",
                        "/settings",
                        "/gaps",
                        "/reports",
                        "/resources",
                      ].includes(item.to),
                  )
                  .map((item) => (
                    <Route
                      key={item.to}
                      path={item.to}
                      element={
                        <Studio
                          key={item.to}
                          path={item.to.slice(1)}
                          title={item.name}
                        />
                      }
                    />
                  ))}
                <Route
                  path="*"
                  element={
                    <Empty
                      title="This page has moved"
                      action={
                        <button
                          className="button"
                          onClick={() => navigate("/")}
                        >
                          Return to overview
                        </button>
                      }
                    >
                      Your research is still in the workspace.
                    </Empty>
                  }
                />
              </Routes>
              {modal && modal !== "project" && (
                <WorkspaceModal type={modal} onClose={closeModal} />
              )}
              {claim && <EvidenceModal claim={claim} onClose={closeClaim} />}
            </WorkspaceContext.Provider>
          ) : (
            <Empty
              title="A new place for your research"
              action={
                <button
                  className="button primary"
                  onClick={() => setModal("project")}
                >
                  <Plus size={16} />
                  Create a project
                </button>
              }
            >
              Give your investigation a name and a question. We’ll keep the
              evidence connected.
            </Empty>
          )}
        </main>
      </div>
      {modal === "project" && (
        <ProjectModal
          onClose={closeModal}
          onCreated={(project) => {
            choose(project.id);
            refresh();
            closeModal();
            navigate("/");
            notify("Your research project is ready.");
          }}
        />
      )}
      {toast && (
        <div className="toast" role="status">
          <span>{toast}</span>
          <button
            className="icon-button"
            aria-label="Dismiss notification"
            onClick={() => setToast("")}
          >
            <X size={16} />
          </button>
        </div>
      )}
    </div>
  );
}

export function ErrorFallback({ children }: { children: ReactNode }) {
  return (
    <div className="app-loading">
      <h1>The workspace needs a refresh.</h1>
      <p>{children}</p>
      <button
        className="button primary"
        onClick={() => window.location.reload()}
      >
        Reload workspace
      </button>
    </div>
  );
}
