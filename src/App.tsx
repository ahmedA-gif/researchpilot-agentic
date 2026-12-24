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
import {
  ChevronDown,
  LayoutGrid,
  LibraryBig,
  Workflow,
  Network,
  FileText,
  Settings2,
  Blocks,
  Menu,
  Plus,
  Search,
  X,
} from "lucide-react";
import { Studio, Theme, MapExplorer } from "./Studio";
import { GuestRoom } from "./Rooms";
import { api, ApiError } from "./api";
import type { Artifact, Project, Snapshot } from "./types";
import { Welcome } from "./Welcome";
import { Empty, Loading, Modal } from "./ui";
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
import { AudioLines, ListChecks } from "lucide-react";
import { Assistant, type Intent } from "./Assistant";
import { CitationCheck } from "./CitationCheck";
import { Login, AccountMenu } from "./dialogs/Login";

import { Frontier, destinations } from "./Frontier";
const groups = [
  ["Research missions", destinations],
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

const primary = [
  ["/", LayoutGrid],
  ["/library", LibraryBig],
  ["/investigations", Workflow],
  ["/evidence", Network],
  ["/reports", FileText],
] as const;

function ToolDirectory({ close }: { close: () => void }) {
  const [term, setTerm] = useState("");
  const matches = nav.filter((item) =>
    item.name.toLowerCase().includes(term.trim().toLowerCase()),
  );
  const navigate = useNavigate();
  return (
    <Modal title="All tools" onClose={close}>
      <div className="directory">
        <input
          data-initial-focus
          type="search"
          aria-label="Search tools"
          placeholder="Search tools, e.g. peer review"
          value={term}
          onChange={(e) => setTerm(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && matches.length) {
              navigate(matches[0].to);
              close();
            }
          }}
        />
        <div className="tool-results">
          {!matches.length && <p>No matching tools. Try a shorter name.</p>}
          {groups.map(([name, items]) => {
            const results = items.filter(([path]) =>
              matches.some((item) => item.to === path),
            );
            return results.length ? (
              <section key={name}>
                <h3>{name}</h3>
                {results.map(([to, label]) => (
                  <NavLink key={to} to={to} onClick={close}>
                    {label}
                  </NavLink>
                ))}
              </section>
            ) : null;
          })}
        </div>
      </div>
    </Modal>
  );
}

export default function App() {
  if (window.location.pathname === "/room") return <GuestRoom />;
  return <WorkspaceApp />;
}

function WorkspaceApp() {
  const cache = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();
  const [selected, setSelected] = useState(
    () =>
      new URLSearchParams(window.location.search).get("project") ||
      localStorage.getItem("researchpilot.project.v1") ||
      "",
  );
  const [modal, setModal] = useState<ModalName>(null);
  const [claim, setClaim] = useState<Artifact | null>(null);
  const [toast, setToast] = useState("");
  const [mobile, setMobile] = useState(false);
  const auth = useQuery({
    queryKey: ["session"],
    queryFn: () =>
      api<{
        authenticated: boolean;
        local_development: boolean;
        username?: string;
      }>("/auth/session"),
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
    if (!import.meta.env.VITE_HOSTED || !workspace.data?.runs.some(activeRun))
      return;
    // A lease prevents two open tabs from processing the same run.
    let disposed = false;
    let timer: number;
    async function dispatch() {
      try {
        await fetch("/api/v1/hosted-worker", {
          method: "POST",
          headers: { "X-Requested-With": "ResearchPilot" },
        });
      } catch {
        /* retry after lease expiry on network interruption */
      }
      if (!disposed) timer = window.setTimeout(dispatch, 15000);
    }
    void dispatch();
    return () => {
      disposed = true;
      window.clearTimeout(timer);
    };
  }, [workspace.data?.runs.some(activeRun), projectId]);
  const [assistant, setAssistant] = useState<string | null>(null);
  const [audit, check] = useState(false);
  const [seed, prefill] = useState("");
  const closeAssistant = useCallback(() => setAssistant(null), []);
  const closeAudit = useCallback(() => check(false), []);
  const closeModal = useCallback(() => {
    setModal(null);
    prefill("");
  }, []);
  const openAssistant = useCallback(() => {
    const selection = window.getSelection();
    setAssistant(
      selection?.anchorNode &&
        document.querySelector("main")?.contains(selection.anchorNode)
        ? selection.toString().trim().slice(0, 2000)
        : "",
    );
  }, []);
  function apply(intent: Intent) {
    closeAssistant();
    if (intent.action === "search") {
      prefill(intent.text.slice(0, 500));
      setModal("search");
      return;
    }
    if (intent.action !== "open") return;
    const id = intent.text;
    if (id === "audit") {
      check(true);
      return;
    }
    if (
      id === "upload" ||
      id === "run" ||
      id === "project" ||
      id === "search"
    ) {
      setModal(id);
      return;
    }
    const path = id === "overview" ? "/" : "/" + id;
    if (nav.some((t) => t.to === path)) navigate(path);
  }
  useEffect(() => {
    const sync = (e: StorageEvent) => {
      if (e.key === "rp-account-update") window.location.replace("/");
    };
    const sessionChanged = () => window.location.replace("/");
    const onRestore = (e: PageTransitionEvent) => {
      if (e.persisted) window.location.reload();
    };
    window.addEventListener("storage", sync);
    window.addEventListener("rp-expired", sessionChanged);
    window.addEventListener("pageshow", onRestore);
    return () => {
      window.removeEventListener("storage", sync);
      window.removeEventListener("rp-expired", sessionChanged);
      window.removeEventListener("pageshow", onRestore);
    };
  }, []);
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
  useEffect(() => {
    const desktop = matchMedia("(min-width: 761px)");
    function reset() {
      if (desktop.matches) setMobile(false);
    }
    desktop.addEventListener("change", reset);
    return () => desktop.removeEventListener("change", reset);
  }, []);
  const choose = (id: string) => {
    setSelected(id);
    localStorage.setItem("researchpilot.project.v1", id);
  };
  const [tools, setTools] = useState(false);
  const closeTools = useCallback(() => setTools(false), []);
  useEffect(() => {
    function keys(e: KeyboardEvent) {
      if (document.querySelector("dialog[open]") && !tools) return;
      if (e.altKey && e.code === "KeyJ" && auth.data?.authenticated && !tools) {
        e.preventDefault();
        setMobile(false);
        openAssistant();
        return;
      }
      if (e.key === "Escape" && !document.querySelector("dialog[open]"))
        setMobile(false);
      if (
        (e.ctrlKey || e.metaKey) &&
        e.key.toLowerCase() === "k" &&
        projectId &&
        !modal &&
        !claim
      ) {
        e.preventDefault();
        setMobile(false);
        setTools((current) => !current);
      }
    }
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, [projectId, modal, claim, tools, openAssistant, auth.data?.authenticated]);
  useEffect(() => {
    setTools(false);
    window.scrollTo(0, 0);
  }, [location.pathname]);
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
    return <Login />;
  const assistants = (
    <>
      <button
        className="voice-launch"
        title="Research assistant · Alt+J"
        aria-label="Research assistant"
        onMouseDown={(e) => e.preventDefault()}
        onClick={openAssistant}
      >
        <AudioLines size={18} />
        <span>Assistant</span>
      </button>
      {auth.data.username && <AccountMenu username={auth.data.username} />}
    </>
  );
  return (
    <div
      className={
        projects.data?.length === 0 ? "app-shell first-project" : "app-shell"
      }
    >
      {assistant !== null && (
        <Assistant
          nav={nav}
          selection={assistant}
          ready={!!workspace.data}
          close={closeAssistant}
          apply={apply}
        />
      )}
      {audit && workspace.data && (
        <CitationCheck
          claims={workspace.data.claims}
          inspect={setClaim}
          close={closeAudit}
        />
      )}
      {projects.data?.length === 0 && (
        <div className="welcome-controls">{assistants}</div>
      )}
      {tools && <ToolDirectory close={closeTools} />}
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
          {primary.map(([to, Icon]) => (
            <NavLink
              key={to}
              to={to}
              end
              className="nav-link"
              onClick={() => setMobile(false)}
            >
              <Icon size={17} />
              {nav.find((item) => item.to === to)?.name}
              {to === "/investigations" &&
                workspace.data?.runs.some(activeRun) && (
                  <i className="live-dot" />
                )}
            </NavLink>
          ))}
          <button
            className="nav-link missions-launch"
            onClick={() => {
              setMobile(false);
              navigate("/missions");
            }}
          >
            <AudioLines size={17} />
            Research studio
          </button>
          <button
            className="nav-link tools-launch"
            aria-haspopup="dialog"
            onClick={() => {
              setMobile(false);
              setTools(true);
            }}
          >
            <Blocks size={17} />
            All tools{" "}
            <kbd>{navigator.platform.includes("Mac") ? "⌘" : "Ctrl+"}K</kbd>
          </button>
          <NavLink
            className="nav-link settings-link"
            to="/settings"
            onClick={() => setMobile(false)}
          >
            <Settings2 size={17} />
            Settings
          </NavLink>
        </nav>
      </aside>
      <div className="main-shell" inert={mobile || undefined}>
        <header className="topbar">
          <div className="breadcrumb">
            <button
              className="icon-button mobile-menu"
              aria-label="Open navigation"
              aria-expanded={mobile}
              onClick={() => setMobile(true)}
            >
              <Menu size={20} />
            </button>
            <span>{workspace.data?.project.name || "Workspace"}</span>
            <span className="breadcrumb-slash">/</span>
            <strong>{pageName}</strong>
          </div>
          <div className="topbar-actions">
            <Theme />
            {projectId && workspace.data && (
              <button
                className="quick-audit"
                title="Check citations"
                aria-label="Check citations"
                onClick={() => check(true)}
              >
                <ListChecks size={19} />
              </button>
            )}
            {projectId && assistants}
            <button
              className="topbar-search"
              onClick={() => setModal("search")}
              disabled={!projectId}
            >
              <Search size={16} />
              <span>Find literature</span>
              <span className="keycap">↗</span>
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
                translate: setAssistant,
                inspectClaim: setClaim,
              }}
            >
              <Routes key={projectId}>
                <Route
                  path="/"
                  element={<Overview onCheck={() => check(true)} />}
                />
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
                        destinations.some(([path]) => path === item.to) ? (
                          <Frontier key={item.to} tool={item.to.slice(1)} />
                        ) : (
                          <Studio
                            key={item.to}
                            path={item.to.slice(1)}
                            title={item.name}
                          />
                        )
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
                <WorkspaceModal seed={seed} type={modal} onClose={closeModal} />
              )}
              {claim && <EvidenceModal claim={claim} onClose={closeClaim} />}
            </WorkspaceContext.Provider>
          ) : (
            <Welcome create={() => setModal("project")} />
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
