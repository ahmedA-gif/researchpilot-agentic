import { SearchHits, type Hits } from "../SearchHits";
import { Link } from "react-router-dom";
import { useCallback, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import {
  FileText,
  Plus,
  Search,
  SlidersHorizontal,
  Upload,
} from "lucide-react";
import type { Paper } from "../types";
import {
  Badge,
  Empty,
  ExternalLink,
  Modal,
  Note,
  PageTitle,
  Status,
} from "../ui";
import { useWorkspace } from "../workspace";

export function Library() {
  const { snapshot, openModal, projectId } = useWorkspace();
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [selected, setSelected] = useState<Paper | null>(null);
  const close = useCallback(() => setSelected(null), []);
  const embeddingIndex = useQuery({
    queryKey: ["embedding-index", projectId, snapshot.documents.length],
    queryFn: () =>
      api<{ indexed: number; total: number }>(
        `/projects/${projectId}/embedding-index`,
      ),
    enabled: !snapshot.project.demo,
    refetchInterval: 15000,
  });
  const papers = snapshot.documents.filter(
    (p) =>
      `${p.title} ${p.authors.join(" ")} ${p.source}`
        .toLowerCase()
        .includes(query.toLowerCase()) &&
      (filter === "all" || p.source === filter),
  );
  return (
    <div className="page-enter">
      <PageTitle
        eyebrow="THE SOURCE MATERIAL"
        title="Your research library."
        description="Every paper is a starting point. Keep the original within reach."
        action={
          <div className="button-group">
            <button className="button" onClick={() => openModal("upload")}>
              <Upload size={16} />
              Upload PDF
            </button>
            <button
              className="button primary"
              onClick={() => openModal("search")}
            >
              <Plus size={16} />
              Find papers
            </button>
          </div>
        }
      />
      <PassageSearch />
      <section className="glass">
        {embeddingIndex.data && (
          <p className="index-coverage">
            Dense index{" "}
            <strong>
              {embeddingIndex.data.indexed} / {embeddingIndex.data.total}
            </strong>{" "}
            searchable passages
          </p>
        )}
        <div className="table-toolbar">
          <div className="search-field">
            <Search size={17} />
            <input
              aria-label="Filter library"
              placeholder="Search titles, authors, or sources…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <div className="filter-select">
            <SlidersHorizontal size={15} />
            <select
              aria-label="Filter by source"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              <option value="all">All sources</option>
              {Array.from(new Set(snapshot.documents.map((p) => p.source))).map(
                (source) => (
                  <option key={source}>{source}</option>
                ),
              )}
            </select>
          </div>
          <span className="result-count">{papers.length} papers</span>
        </div>
        <div className="library-table">
          <div className="table-heading">
            <span>PAPER / AUTHOR</span>
            <span>YEAR</span>
            <span>SOURCE</span>
            <span>STATUS</span>
          </div>
          {papers.map((paper, i) => (
            <button
              className="library-row"
              key={paper.id}
              onClick={() => setSelected(paper)}
            >
              <div>
                <span className="paper-index">
                  {(i + 1).toString().padStart(2, "0")}
                </span>
                <div>
                  <h3>{paper.title}</h3>
                  <p>
                    {paper.authors.join(", ") || "Author metadata unavailable"}
                  </p>
                </div>
              </div>
              <span className="mono">{paper.year || "—"}</span>
              <span>{paper.source}</span>
              <Status value={paper.status} />
            </button>
          ))}
        </div>
        {!papers.length && (
          <Empty
            title={
              query ? "No papers match this search" : "Start with a source"
            }
          >
            Search scholarly literature or upload a paper to begin building your
            evidence base.
          </Empty>
        )}
      </section>
      {selected && (
        <Modal title="Paper details" onClose={close} wide>
          <div className="paper-detail">
            <Badge>
              {selected.source} · {selected.year || "Year unavailable"}
            </Badge>
            <h2>{selected.title}</h2>
            <p>{selected.authors.join(", ")}</p>
            <div className="detail-grid">
              <div>
                <span>INGESTION STATUS</span>
                <Status value={selected.status} />
              </div>
              <div>
                <span>PAGES</span>
                <strong>{selected.pages || "Abstract only"}</strong>
              </div>
            </div>
            {selected.status === "needs_ocr" && (
              <Note>
                This PDF needs OCR before its contents can be searched.
              </Note>
            )}
            <div className="button-group">
              <Link className="button" to={"/reader?paper=" + selected.id}>
                Read paper
              </Link>
              {selected.url && (
                <ExternalLink href={selected.url}>
                  Open original source
                </ExternalLink>
              )}
              {selected.filename && (
                <a
                  className="button primary"
                  href={`/api/v1/projects/${projectId}/documents/${selected.id}/file`}
                  target="_blank"
                  rel="noreferrer"
                >
                  <FileText size={16} />
                  Read PDF
                </a>
              )}
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}

function PassageSearch() {
  const { projectId, snapshot } = useWorkspace();
  const [documentId, setDocumentId] = useState("");
  const [input, setInput] = useState("");
  const [strategy, setStrategy] = useState("lexical");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Hits>();
  return (
    <details className="studio sheet">
      <summary>Search inside papers</summary>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError("");
          setResult(undefined);
          try {
            setResult(
              await api("/projects/" + projectId + "/studio/search", {
                method: "POST",
                body: JSON.stringify({
                  query: input,
                  strategy,
                  document: documentId,
                }),
              }),
            );
          } catch (err) {
            setError(err instanceof Error ? err.message : "Search failed");
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          Passage query
          <input
            required
            minLength={2}
            maxLength={1000}
            value={input}
            onChange={(e) => setInput(e.target.value)}
          />
        </label>
        <label>
          Search within
          <select
            value={documentId}
            onChange={(e) => {
              setDocumentId(e.target.value);
              setResult(undefined);
            }}
          >
            <option value="">All library papers</option>
            {snapshot.documents.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        </label>
        <label>
          Retrieval
          <select
            value={strategy}
            onChange={(e) => setStrategy(e.target.value)}
          >
            <option value="lexical">Keyword · BM25</option>
            <option value="dense">Semantic · indexed passages</option>
            <option value="hybrid">Hybrid · reciprocal rank fusion</option>
          </select>
        </label>
        {strategy !== "lexical" && (
          <p>
            Uncached queries use one NVIDIA embedding call. Semantic coverage
            depends on indexed passages.
          </p>
        )}
        <button className="button" disabled={busy}>
          {busy ? "Searching…" : "Find passages"}
        </button>
      </form>
      {error && <Note>{error}</Note>}
      {result && <SearchHits result={result} />}
    </details>
  );
}
