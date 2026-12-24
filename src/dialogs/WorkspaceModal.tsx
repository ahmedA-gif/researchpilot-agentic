import { SearchHits, type Hits, type LocationMatch } from "../SearchHits";
import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Check,
  Clock3,
  Loader2,
  Plus,
  Search,
  ShieldCheck,
  Upload,
} from "lucide-react";
import { api, post } from "../api";
import type { SearchPaper } from "../types";
import { errorMessage } from "../utils";
import { Badge, Empty, ExternalLink, Modal, Note } from "../ui";
import { useWorkspace } from "../workspace";
import type { ModalName } from "../workspace";

export function WorkspaceModal({
  seed = "",
  type,
  onClose,
}: {
  seed?: string;
  type: Exclude<ModalName, "project" | null>;
  onClose: () => void;
}) {
  if (type === "run") return <RunModal onClose={onClose} />;
  if (type === "search") return <SearchModal seed={seed} onClose={onClose} />;
  return <UploadModal onClose={onClose} />;
}

function RunModal({ onClose }: { onClose: () => void }) {
  const { snapshot, projectId, refresh, notify } = useWorkspace();
  const navigate = useNavigate();
  const [objective, setObjective] = useState(snapshot.project.question);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [calls, setCalls] = useState(30);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await post(`/projects/${projectId}/runs`, {
        objective,
        budget: {
          max_calls: calls,
          max_strong_calls: 12,
          max_tokens: 200000,
          deadline_seconds: 1200,
        },
      });
      refresh();
      onClose();
      navigate("/investigations");
      notify("Your investigation is queued. Follow its progress here.");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title="Start an investigation" onClose={onClose}>
      <form className="modal-form" onSubmit={submit}>
        <p className="form-intro">
          A focused question gives the research agents a clear direction.
        </p>
        <label>
          Research objective
          <textarea
            autoFocus
            required
            minLength={10}
            maxLength={3000}
            rows={5}
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            placeholder="What question should the investigation explore?"
          />
        </label>
        <label>
          Model call budget
          <select
            value={calls}
            onChange={(e) => setCalls(Number(e.target.value))}
          >
            <option value={20}>Focused · up to 20 calls</option>
            <option value={30}>Balanced · up to 30 calls</option>
            <option value={60}>Extended · up to 60 calls</option>
          </select>
        </label>
        <div className="run-summary">
          <span>
            <Clock3 size={14} />
            20 minute active limit
          </span>
          <span>
            <ShieldCheck size={14} />
            Evidence verification included
          </span>
        </div>
        {error && <div className="error-box">{error}</div>}
        <div className="modal-footer">
          <button className="button" type="button" onClick={onClose}>
            Cancel
          </button>
          <button className="button primary" disabled={busy}>
            {busy ? (
              <Loader2 size={16} className="spin" />
            ) : (
              <ArrowRight size={16} />
            )}
            Begin investigation
          </button>
        </div>
      </form>
    </Modal>
  );
}

function SearchModal({ onClose, seed }: { onClose: () => void; seed: string }) {
  const { projectId, refresh, notify } = useWorkspace();
  const [query, setQuery] = useState(seed);
  const [submitted, setSubmitted] = useState("");
  const [matches, setMatches] = useState<Record<string, LocationMatch | null>>(
    {},
  );
  const library = useQuery({
    queryKey: ["literature-local", projectId, submitted],
    enabled: !!submitted,
    retry: false,
    queryFn: () =>
      post<Hits>("/projects/" + projectId + "/studio/search", {
        query: submitted,
        strategy: "lexical",
      }),
  });
  const [papers, setPapers] = useState<SearchPaper[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState("");
  const [added, setAdded] = useState<Set<string>>(new Set());
  const [error, setError] = useState("");
  async function search(event: FormEvent) {
    event.preventDefault();
    setSubmitted(query.trim());
    setPapers(null);
    setMatches({});
    setBusy(true);
    setError("");
    try {
      if (/^(10\.|https:\/\/doi\.org\/)/.test(query.trim())) {
        const result = await api<{ paper: SearchPaper }>(
          `/projects/${projectId}/doi?doi=${encodeURIComponent(query.trim())}`,
        );
        setPapers([result.paper]);
      } else {
        const result = await api<{
          papers: SearchPaper[];
          highlights: Record<string, LocationMatch | null>;
        }>(`/projects/${projectId}/search?q=${encodeURIComponent(query)}`);
        setMatches(result.highlights || {});
        setPapers(result.papers);
      }
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function add(paper: SearchPaper) {
    setAdding(paper.external_id);
    try {
      await post(`/projects/${projectId}/documents/import`, paper);
      setAdded((prev) => new Set(prev).add(paper.external_id));
      refresh();
      notify("Paper added to your library.");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setAdding("");
    }
  }
  return (
    <Modal title="Find your next source" onClose={onClose} wide>
      <div className="modal-form">
        <form className="literature-search" onSubmit={search}>
          <div className="search-field">
            <Search size={18} />
            <input
              autoFocus
              required
              minLength={3}
              maxLength={500}
              aria-label="Literature search query"
              placeholder="A question, topic, or paper title…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <button className="button primary" disabled={busy}>
            {busy ? (
              <Loader2 size={16} className="spin" />
            ) : (
              <Search size={16} />
            )}
            Search
          </button>
        </form>
        {library.data && (
          <SearchHits result={library.data} onSelect={onClose} />
        )}
        {library.isError && <Note>{errorMessage(library.error)}</Note>}
        <div className="search-source">
          <span className="status-dot" />
          SCHOLARLY DISCOVERY · OPENALEX
        </div>
        {error && <div className="error-box">{error}</div>}
        {papers ? (
          <div className="search-results">
            {papers.map((paper) => (
              <article key={paper.external_id}>
                <div>
                  <Badge>
                    {paper.year} · {paper.source}
                  </Badge>
                  <h3>{paper.title}</h3>
                  <p>{paper.authors.slice(0, 3).join(", ")}</p>
                  {matches[paper.external_id] ? (
                    <div className="abstract-hit">
                      <small>Abstract match · page unavailable</small>
                      <p>
                        <mark className="source-quote">
                          {matches[paper.external_id]?.quote}
                        </mark>
                      </p>
                      <details>
                        <summary>Read full abstract</summary>
                        <p>{paper.abstract}</p>
                      </details>
                    </div>
                  ) : (
                    <p className="search-abstract">
                      {paper.abstract ||
                        "No abstract available. Import metadata and add the full text separately."}
                    </p>
                  )}
                  <ExternalLink href={paper.url}>View original</ExternalLink>
                </div>
                <button
                  className="button small"
                  disabled={
                    adding === paper.external_id || added.has(paper.external_id)
                  }
                  onClick={() => add(paper)}
                >
                  {adding === paper.external_id ? (
                    <Loader2 size={14} className="spin" />
                  ) : added.has(paper.external_id) ? (
                    <Check size={14} />
                  ) : (
                    <Plus size={14} />
                  )}{" "}
                  {added.has(paper.external_id) ? "Added" : "Add"}
                </button>
              </article>
            ))}
            {!papers.length && (
              <Empty title="No papers found">
                Try a broader topic or a different phrase.
              </Empty>
            )}
          </div>
        ) : (
          <div className="search-intro">
            <BookOpen size={28} strokeWidth={1} />
            <h3>Good questions begin with good sources.</h3>
            <p>
              Search scholarly metadata and available abstracts.
              <br />
              Add the papers you want to investigate.
            </p>
          </div>
        )}
      </div>
    </Modal>
  );
}

function UploadModal({ onClose }: { onClose: () => void }) {
  const { projectId, refresh, notify } = useWorkspace();
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const input = useRef<HTMLInputElement>(null);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    if (import.meta.env.VITE_HOSTED && file.size > 4000000) {
      setError("Upload a PDF smaller than 4 MB on this deployment.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const body = new FormData();
      body.append("file", file);
      await api(`/projects/${projectId}/documents`, { method: "POST", body });
      refresh();
      onClose();
      notify("Your PDF has been added to the library.");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title="Bring your own paper" onClose={onClose}>
      <form className="modal-form" onSubmit={submit}>
        <input
          ref={input}
          type="file"
          accept="application/pdf,.pdf"
          className="sr-only"
          aria-label="Choose PDF file"
          onChange={(e) => setFile(e.target.files?.[0] || null)}
        />
        <button
          type="button"
          className="upload-zone"
          onClick={() => input.current?.click()}
        >
          <Upload size={30} strokeWidth={1} />
          <h3>{file ? file.name : "Choose a research paper"}</h3>
          <p>
            {file
              ? `${(file.size / 1024 / 1024).toFixed(2)} MB`
              : import.meta.env.VITE_HOSTED
                ? "PDF · up to 4 MB · up to 100 pages"
                : "PDF · up to 25 MB · up to 100 pages"}
          </p>
          <span>
            Browse files
            <ArrowUpRight size={14} />
          </span>
        </button>
        <Note>
          Text and page locations are preserved for evidence inspection. Scanned
          documents may need OCR.
        </Note>
        {error && <div className="error-box">{error}</div>}
        <div className="modal-footer">
          <button type="button" className="button" onClick={onClose}>
            Cancel
          </button>
          <button className="button primary" disabled={!file || busy}>
            {busy ? (
              <Loader2 size={16} className="spin" />
            ) : (
              <Upload size={16} />
            )}
            Add to library
          </button>
        </div>
      </form>
    </Modal>
  );
}
