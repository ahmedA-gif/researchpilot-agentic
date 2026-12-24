import { Horizon } from "../Horizon";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Compass,
  GitBranch,
  Loader2,
  Network,
  Plus,
} from "lucide-react";
import { post } from "../api";
import { text, strings } from "../types";
import { activeRun, artifactStatus, errorMessage } from "../utils";
import { Empty, ExternalLink, SectionHead, Status } from "../ui";
import { EvidenceGraph } from "../Graph";
import { useWorkspace } from "../workspace";

export function Overview({ onCheck }: { onCheck: () => void }) {
  const { snapshot: s, projectId, openModal, inspectClaim } = useWorkspace();
  const navigate = useNavigate();
  const current = s.claims.filter((c) => !c.superseded);
  const supported = current.filter(
    (c) =>
      text(c.body.status) === "supported" &&
      !c.needs_revalidation &&
      strings(c.body.evidence_ids).length > 0,
  ).length;
  const pending = current.length - supported;
  const running = s.runs.filter(activeRun).length;
  const currentGaps = s.gaps.filter((gap) => !gap.superseded);
  if (!s.documents.length && !s.runs.length)
    return (
      <div className="overview-page page-enter">
        <div className="overview-heading">
          <h1>Research overview</h1>
        </div>
        <div className="bento-grid starter">
          <section
            className="research-hero bento-panel"
            aria-labelledby="research-question"
          >
            <Horizon />
            <div className="hero-copy">
              <div className="eyebrow">YOUR RESEARCH QUESTION</div>
              <h2 id="research-question">
                {s.project.question || "What would you like to understand?"}
              </h2>
            </div>
          </section>
          <section className="bento-panel first-actions">
            <h2>Start with a source</h2>
            <p>Search for published work or bring a paper you already have.</p>
            <button
              className="button primary"
              onClick={() => openModal("search")}
            >
              Find papers <ArrowRight size={16} />
            </button>
            <button className="button" onClick={() => openModal("upload")}>
              Upload PDF
            </button>
            <button className="text-link" onClick={() => openModal("run")}>
              Start an investigation instead <ArrowUpRight size={15} />
            </button>
          </section>
        </div>
      </div>
    );
  return (
    <div className="page-enter overview-page">
      <div className="overview-heading">
        <div>
          <h1>Research overview</h1>
        </div>
        <button
          className="button primary"
          onClick={() => openModal(s.documents.length ? "run" : "upload")}
        >
          <Plus size={16} />
          {s.documents.length ? "New investigation" : "Upload PDF"}
        </button>
      </div>
      <UpdateNotice />
      {current.length > 0 && (
        <button className="review-brief" onClick={onCheck}>
          <div className="review-summary">
            <strong>Citation check</strong>
            <span>
              {pending === 0
                ? "All current claims have supporting links"
                : pending === 1
                  ? "1 claim needs review"
                  : pending + " claims need review"}
            </span>
          </div>
          <div className="evidence-meter" aria-hidden="true">
            {Array.from({ length: 32 }, (_, i) => (
              <i
                key={i}
                className={
                  i < Math.round((32 * supported) / current.length)
                    ? "linked"
                    : ""
                }
                style={{ animationDelay: i * 17 + "ms" }}
              />
            ))}
          </div>
          <span>
            Inspect claims <ArrowRight size={15} />
          </span>
        </button>
      )}
      <div className="bento-grid">
        <section
          className="research-hero bento-panel"
          aria-labelledby="research-question"
        >
          <Horizon />
          <div className="hero-copy">
            <div className="eyebrow">CURRENT RESEARCH QUESTION</div>
            <h2 id="research-question">
              {s.project.question || "What would you like to understand next?"}
            </h2>
            <div className="hero-bottom">
              <button
                className="text-link"
                onClick={() =>
                  running
                    ? navigate("/investigations")
                    : openModal(s.documents.length ? "run" : "search")
                }
              >
                {running
                  ? "Watch progress"
                  : s.documents.length
                    ? "Explore this question"
                    : "Find relevant papers"}
                <ArrowUpRight size={16} />
              </button>
            </div>
          </div>
        </section>
        {[
          {
            area: "papers",
            label: "Papers in library",
            value: s.documents.length,
            note: `${s.documents.filter((paper) => paper.pages > 0).length} with full-text PDFs`,
            icon: BookOpen,
            path: "/library",
          },
          {
            area: "claims",
            label: "Evidence-linked claims",
            value: current.length,
            note: `${supported} supported by verification`,
            icon: Network,
            path: "/evidence",
          },
          {
            area: "directions",
            label: "Research directions",
            value: currentGaps.length,
            note: `${currentGaps.filter((gap) => artifactStatus(gap) === "approved").length} approved`,
            icon: Compass,
            path: "/gaps",
          },
          {
            area: "active",
            label: "Active investigations",
            value: running,
            note: `${s.runs.length} total investigations`,
            icon: GitBranch,
            path: "/investigations",
          },
        ].map(({ area, label, value, note, icon: Icon, path }) => (
          <button
            className={`metric bento-panel bento-${area}`}
            key={label}
            onClick={() => navigate(path)}
          >
            <div className="metric-label">
              {label}
              <Icon size={16} />
            </div>
            <strong>{value}</strong>
            <span>{note}</span>
          </button>
        ))}
        <section className="bento-panel evidence-preview">
          <SectionHead
            label="Evidence network"
            action={
              <button
                className="text-link"
                onClick={() => navigate("/evidence")}
              >
                Explore graph
                <ArrowUpRight size={14} />
              </button>
            }
          />
          <EvidenceGraph
            projectId={projectId}
            papers={s.documents}
            claims={s.claims}
            compact
            onClaim={inspectClaim}
            onExpand={() => navigate("/evidence")}
          />
        </section>
        <section className="bento-panel direction-preview">
          <SectionHead label="Research hypotheses" count={currentGaps.length} />
          {currentGaps.length ? (
            <div className="direction-list">
              {currentGaps.slice(0, 3).map((gap) => (
                <button
                  key={gap.id}
                  className="direction-item"
                  onClick={() => navigate("/gaps")}
                >
                  <div>
                    <Status value={artifactStatus(gap)} />
                    <h3>{text(gap.body.title)}</h3>
                    <p>{text(gap.body.description)}</p>
                  </div>
                  <ArrowUpRight size={17} />
                </button>
              ))}
            </div>
          ) : (
            <Empty title="Room for a new question">
              An investigation will propose research directions and search for
              counter-evidence.
            </Empty>
          )}
          <button
            className="panel-footer-link"
            onClick={() => navigate("/gaps")}
          >
            Review research directions
            <ArrowRight size={15} />
          </button>
        </section>
        <section className="bento-panel recent-library">
          <SectionHead
            label="Recent papers"
            count={s.documents.length}
            action={
              <button
                className="text-link"
                onClick={() => navigate("/library")}
              >
                View library
                <ArrowUpRight size={14} />
              </button>
            }
          />
          {s.documents.length ? (
            <div className="reading-list">
              {s.documents.slice(0, 3).map((paper) => (
                <div className="reading-row" key={paper.id}>
                  <span className="paper-source">{paper.source}</span>
                  <div className="reading-title">
                    <h3>
                      <ExternalLink href={paper.url}>
                        {paper.title}
                      </ExternalLink>
                    </h3>
                    <p>
                      {paper.authors.slice(0, 2).join(", ")}
                      {paper.authors.length > 2 ? " et al." : ""}
                      <span>·</span>
                      {paper.year}
                    </p>
                  </div>
                  <Status value={paper.status} />
                  <button
                    className="icon-button"
                    aria-label={`View ${paper.title}`}
                    onClick={() =>
                      navigate("/reader?paper=" + encodeURIComponent(paper.id))
                    }
                  >
                    <ArrowUpRight size={17} />
                  </button>
                </div>
              ))}
            </div>
          ) : (
            <Empty
              title="Build your reading list"
              action={
                <button className="button" onClick={() => openModal("search")}>
                  Find your first paper
                </button>
              }
            >
              Search the literature or bring your own PDFs.
            </Empty>
          )}
        </section>
      </div>
    </div>
  );
}

function UpdateNotice() {
  const { snapshot, projectId, refresh, notify } = useWorkspace();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const affected = [
    ...snapshot.gaps,
    ...snapshot.reports,
    ...snapshot.experiments,
  ].filter((item) => item.needs_revalidation && !item.superseded);
  if (!affected.length) return null;
  async function revalidate() {
    setBusy(true);
    try {
      await post(`/projects/${projectId}/updates`, {});
      refresh();
      navigate("/investigations");
      notify("Evidence revalidation is queued.");
    } catch (error) {
      notify(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="update-notice">
      <div>
        <span className="eyebrow">YOUR EVIDENCE HAS EVOLVED</span>
        <p>
          {affected.length}{" "}
          {affected.length === 1 ? "artifact needs" : "artifacts need"} another
          look after changes to the source material.
        </p>
      </div>
      <button className="button small" disabled={busy} onClick={revalidate}>
        {busy ? (
          <Loader2 size={14} className="spin" />
        ) : (
          <GitBranch size={14} />
        )}
        Revalidate evidence
      </button>
    </div>
  );
}
