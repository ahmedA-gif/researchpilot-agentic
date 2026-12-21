import { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowUpRight,
  Check,
  Loader2,
  Plus,
  Search,
  ShieldCheck,
} from "lucide-react";
import { post } from "../api";
import type { Artifact } from "../types";
import { text, strings, objects } from "../types";
import { artifactStatus, errorMessage } from "../utils";
import { Empty, Note, PageTitle, SectionHead, Status } from "../ui";
import { useWorkspace } from "../workspace";

export function Gaps() {
  const { snapshot, projectId, refresh, notify, openModal, inspectClaim } =
    useWorkspace();
  const [pending, setPending] = useState("");
  const navigate = useNavigate();
  const revisions = new Map(snapshot.gaps.map(gap => [gap.id, gap]));
  async function act(id: string, action: string) {
    setPending(id);
    try {
      await post(`/projects/${projectId}/artifacts/${id}/actions`, { action });
      refresh();
      notify(
        action === "challenge"
          ? "A counter-evidence investigation has been queued."
          : `Research direction ${action === "approve" ? "approved" : "rejected"}.`,
      );
      if (action === "challenge") navigate("/investigations");
    } catch (e) {
      notify(errorMessage(e));
    } finally {
      setPending("");
    }
  }
  return (
    <div className="page-enter">
      <PageTitle
        eyebrow="QUESTIONS WORTH PURSUING"
        title="The next good question."
        description="Research gaps are hypotheses. Challenge them before committing to a direction."
        action={
          <button className="button primary" onClick={() => openModal("run")}>
            <Plus size={16} />
            Investigate a question
          </button>
        }
      />
      <Note>
        Approval selects a research direction. It does not establish that a gap
        is novel or that an experiment is ready.
      </Note>
      <div className="gap-grid">
        {snapshot.gaps
          .filter((gap) => !gap.superseded)
          .map((gap, i) => (
            <article key={gap.id} className="glass gap-card">
              <div className="gap-top">
                <span className="mono">
                  DIRECTION {(i + 1).toString().padStart(2, "0")}
                </span>
                <Status value={artifactStatus(gap)} />
              </div>
              <h2>{text(gap.body.title)}</h2>
              <p>{text(gap.body.description)}</p>
              <div className="gap-evidence">
                <div>
                  <span>SUPPORTING CLAIMS</span>
                  <strong>
                    {strings(gap.body.claim_ids)
                      .length.toString()
                      .padStart(2, "0")}
                  </strong>
                </div>
                <div>
                  <span>COUNTER-EVIDENCE</span>
                  <strong>
                    {Array.isArray(gap.body.counter_evidence)
                      ? gap.body.counter_evidence.length
                          .toString()
                          .padStart(2, "0")
                      : "—"}
                  </strong>
                </div>
              </div>
              <div className="gap-limit">
                <ShieldCheck size={16} />
                <p>
                  {text(
                    gap.body.limitation,
                    "Review source coverage before proceeding.",
                  )}
                </p>
              </div>
              <details>
                <summary>Inspect challenge & evidence</summary>
                {gap.supersedes && <p className="mono">Revision of {gap.supersedes.slice(0, 8)}</p>}
                <p>Search status: {text((gap.body.counter_search as Record<string, unknown> | undefined)?.status, "not run")}</p>
                <p>{text(gap.body.counter_query)}</p>
                <p>{text(gap.body.counter_explanation)}</p>
                {strings(gap.body.counter_evidence).length > 0 && (
                  <button
                    className="text-link"
                    onClick={() =>
                      inspectClaim({
                        ...gap,
                        body: {
                          statement: text(gap.body.title),
                          evidence_ids: strings(gap.body.counter_evidence),
                          status: "counter_evidence",
                        },
                      })
                    }
                  >
                    Inspect counter-evidence
                    <ArrowUpRight size={14} />
                  </button>
                )}
                {objects(gap.body.counter_evidence).map((item, j) => (
                  <p key={j}>
                    {text(
                      item.title,
                      text(item.statement, JSON.stringify(item)),
                    )}
                  </p>
                ))}
              </details>
              {gap.supersedes && revisions.has(gap.supersedes) && (
                <RevisionComparison previous={revisions.get(gap.supersedes)!} current={gap} />
              )}
              <div className="gap-actions">
                <button
                  className="button"
                  disabled={pending === gap.id || snapshot.project.demo}
                  onClick={() => act(gap.id, "challenge")}
                >
                  <Search size={14} />
                  Challenge
                </button>
                <button
                  className="text-link muted"
                  disabled={pending === gap.id || snapshot.project.demo}
                  onClick={() => act(gap.id, "reject")}
                >
                  Reject
                </button>
                <button
                  className="button primary"
                  disabled={
                    pending === gap.id ||
                    snapshot.project.demo ||
                    artifactStatus(gap) === "approved" ||
                    gap.body.status === "weakened" ||
                    (gap.body.counter_search as Record<string, unknown> | undefined)?.status !== "complete" ||
                    gap.needs_revalidation
                  }
                  onClick={() => act(gap.id, "approve")}
                >
                  {pending === gap.id ? (
                    <Loader2 size={14} className="spin" />
                  ) : (
                    <Check size={14} />
                  )}
                  Approve
                </button>
              </div>
            </article>
          ))}
      </div>
      {snapshot.gaps.some(gap => gap.superseded) && <section className="glass review-section">
        <SectionHead label="Previous hypothesis revisions" count={snapshot.gaps.filter(gap => gap.superseded).length} />
        {snapshot.gaps.filter(gap => gap.superseded).map(gap => <details className="gap-card" key={gap.id}>
          <summary>{text(gap.body.title)} · {gap.id.slice(0, 8)}</summary>
          <p>{text(gap.body.counter_explanation)}</p>
          <a className="text-link" href={`/api/v1/projects/${projectId}/artifacts/${gap.id}?format=json`}>Download revision</a>
        </details>)}
      </section>}
      {!snapshot.gaps.length && (
        <section className="glass">
          <Empty title="A little uncertainty is a useful beginning">
            An investigation will connect your evidence to researchable
            questions and look for work that could challenge them.
          </Empty>
        </section>
      )}
      <ReviewList reviews={snapshot.reviews} />
    </div>
  );
}

function RevisionComparison({ previous, current }: { previous: Artifact; current: Artifact }) {
  const { inspectClaim, snapshot } = useWorkspace();
  const priorEvidence = strings(previous.body.counter_evidence);
  const currentEvidence = strings(current.body.counter_evidence);
  const added = currentEvidence.filter(id => !priorEvidence.includes(id));
  const removed = priorEvidence.filter(id => !currentEvidence.includes(id));
  function openPassages(revision: Artifact, ids: string[]) {
    inspectClaim({
      ...revision,
      body: { statement: text(revision.body.title), evidence_ids: ids, status: "counter_evidence" },
    });
  }
  return <details className="revision-comparison">
    <summary>Compare challenge revisions</summary>
    <div className="revision-columns">
      {[previous, current].map((revision, index) => <div key={revision.id}>
        <h3>{index === 0 ? "Previous" : "Current"} · {revision.id.slice(0, 8)}</h3>
        <Status value={text(revision.body.status, "candidate")} />
        <p>{text(revision.body.counter_explanation, "No explanation recorded.")}</p>
      </div>)}
    </div>
    <div className="button-group">
      {added.length > 0 && <button className="text-link" onClick={() => openPassages(current, added)}>Added passages ({added.length})</button>}
      {removed.length > 0 && <button className="text-link" onClick={() => openPassages(previous, removed)}>Removed passages ({removed.length})</button>}
      {added.length === 0 && removed.length === 0 && <p>The counter-evidence passages are the same in both revisions.</p>}
    </div>
    <ReviewerDifferences previousId={previous.id} currentId={current.id} reviews={snapshot.reviews} />
  </details>;
}

function ReviewerDifferences({ previousId, currentId, reviews }: {
  previousId: string;
  currentId: string;
  reviews: Artifact[];
}) {
  const [roleFilter, setRoleFilter] = useState("");
  const [includeRetained, setIncludeRetained] = useState(false);
  const roles = ["evidence", "methodology", "reproducibility"];
  const normalized = (value: string) => value.trim().replace(/\s+/g, " ").toLowerCase();
  const reviewAt = (id: string, role: string) => reviews
    .filter(review => text(review.body.role) === role && strings(review.body.input_gap_ids).includes(id))
    .reduce<Artifact | undefined>((latest, review) => !latest || latest.created < review.created ? review : latest, undefined);
  return <section className="reviewer-differences">
    <h3>Reviewer objections</h3>
    <p>Compared by reviewer role and wording. An objection that is no longer listed may still need follow-up.</p>
    <div className="quote-tools">
      <label>Reviewer <select value={roleFilter} onChange={event => setRoleFilter(event.target.value)}>
        <option value="">All reviewers</option>
        {roles.map(role => <option key={role}>{role}</option>)}
      </select></label>
      <label><input type="checkbox" checked={includeRetained} onChange={event => setIncludeRetained(event.target.checked)} /> Show retained objections</label>
    </div>
    {roles.filter(role => !roleFilter || role === roleFilter).map(role => {
      const before = reviewAt(previousId, role);
      const after = reviewAt(currentId, role);
      if (!before || !after) return <div className="reviewer-diff" key={role}><h4>{role}</h4>
        <p>{!before && !after ? "Neither revision has this review." : !before ? "Previous revision has no recorded review for this role." : "Current revision has no recorded review for this role."}</p>
        {strings((after ?? before)?.body.objections).map(objection => <p key={objection}>{objection}</p>)}
      </div>;
      const baseline = new Map(strings(before.body.objections).map(item => [normalized(item), item]));
      const latest = new Map(strings(after.body.objections).map(item => [normalized(item), item]));
      const added = [...latest].filter(([key]) => !baseline.has(key)).map(([, value]) => value);
      const noLongerListed = [...baseline].filter(([key]) => !latest.has(key)).map(([, value]) => value);
      const retained = [...latest].filter(([key]) => baseline.has(key)).map(([, value]) => value);
      const groups = [
        { label: "Added", items: added },
        { label: "No longer listed", items: noLongerListed },
        ...(includeRetained ? [{ label: "Retained", items: retained }] : []),
      ];
      return <div className="reviewer-diff" key={role}>
        <h4>{role}</h4>
        {!added.length && !noLongerListed.length && <p>No wording changes.</p>}
        {groups.filter(group => group.items.length > 0).map(group => <div key={group.label}>
          <strong>{group.label} ({group.items.length})</strong>
          <ul>{group.items.map(item => <li key={item}>{item}</li>)}</ul>
        </div>)}
      </div>;
    })}
  </section>;
}

function ReviewList({ reviews }: { reviews: Artifact[] }) {
  if (!reviews.length) return null;
  return (
    <section className="glass review-section">
      <SectionHead label="Independent perspectives" count={reviews.length} />
      <div className="review-grid">
        {reviews.map((review) => (
          <article key={review.id}>
            <span className="eyebrow">
              {text(review.body.role, "Reviewer")}
            </span>
            <h3>{text(review.body.verdict).replaceAll("_", " ")}</h3>
            <p>{text(review.body.summary)}</p>
            {strings(review.body.objections).map((objection, i) => (
              <p key={i} className="review-objection">
                {objection}
              </p>
            ))}
          </article>
        ))}
      </div>
    </section>
  );
}
