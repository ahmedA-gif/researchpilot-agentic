import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight } from "lucide-react";
import { text, strings } from "../types";
import { Empty, PageTitle, SectionHead, Status } from "../ui";
import { EvidenceGraph } from "../Graph";
import { useWorkspace } from "../workspace";

export function EvidencePage() {
  const { snapshot, projectId, inspectClaim } = useWorkspace();
  const [filter, setFilter] = useState("all");
  const claims = snapshot.claims.filter(
    (c) => filter === "all" || text(c.body.status) === filter,
  );
  const changedArtifacts = [...snapshot.gaps, ...snapshot.reports, ...snapshot.experiments]
    .filter(artifact => artifact.needs_revalidation && !artifact.superseded);
  return (
    <div className="page-enter">
      <PageTitle
        eyebrow="KNOWLEDGE WITH A PAPER TRAIL"
        title="See how it connects."
        description="Follow a claim to its source, and keep uncertainty in the picture."
      />
      <div className="glass full-graph">
        <SectionHead
          label="Evidence network"
          count={snapshot.documents.length}
        />
        <EvidenceGraph
          projectId={projectId}
          papers={snapshot.documents}
          claims={snapshot.claims}
          onClaim={inspectClaim}
        />
      </div>
      {changedArtifacts.length > 0 && <section className="glass claim-section">
        <SectionHead label="Evidence changes to review" count={changedArtifacts.length} />
        {changedArtifacts.map(artifact => <Link className="claim-row" key={artifact.id}
          to={artifact.kind === "gap" ? "/gaps" : "/reports"}>
          <span className="mono">{artifact.kind}</span>
          <div>
            <p>{text(artifact.body.title, text(artifact.body.hypothesis, "Research artifact"))}</p>
            <span>New sources were added after this evidence snapshot.</span>
          </div>
          <Status value="needs_revalidation" />
          <ArrowUpRight size={16} />
        </Link>)}
      </section>}
      <section className="glass claim-section">
        <SectionHead
          label="The claim ledger"
          count={snapshot.claims.length}
          action={
            <select
              className="small-select"
              aria-label="Filter claims"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              <option value="all">All evidence states</option>
              <option value="supported">Supported</option>
              <option value="candidate">Candidate</option>
              <option value="contradicted">Contradicted</option>
              <option value="insufficient">Insufficient</option>
            </select>
          }
        />
        {claims.map((claim, i) => (
          <button
            key={claim.id}
            className="claim-row"
            onClick={() => inspectClaim(claim)}
          >
            <span className="paper-index">
              C{(i + 1).toString().padStart(2, "0")}
            </span>
            <div>
              <p>{text(claim.body.statement)}</p>
              <span>
                {text(claim.body.category, "Research claim")} ·{" "}
                {strings(claim.body.evidence_ids).length} evidence references
              </span>
            </div>
            <Status value={text(claim.body.status, "candidate")} />
            <ArrowUpRight size={16} />
          </button>
        ))}
        {!claims.length && (
          <Empty title="Evidence begins with a source">
            Run an investigation to extract and verify source-linked claims.
          </Empty>
        )}
      </section>
    </div>
  );
}
