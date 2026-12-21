import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Plus, Play } from "lucide-react";
import { api, post } from "../api";
import type { RunEvent } from "../types";
import { activeRun, date, errorMessage } from "../utils";
import { Empty, PageTitle, SectionHead, Status } from "../ui";
import { useWorkspace } from "../workspace";

type AgentReferences = {
  evidence_ids: string[];
  claim_ids: string[];
  gap_ids: string[];
  review_ids: string[];
  report_id: string | null;
  experiment_id: string | null;
};

type Handoff = {
  id: string;
  version: number;
  wire?: {fipa_acl:string;kqml:string};
  performative?: string;
  sender: string;
  recipient: string;
  previous_id: string | null;
  retrieval_round: number;
  inputs: AgentReferences;
  outputs: AgentReferences;
  query_count: number;
  constraints_revision_id: string | null;
};

const agentName = (id: string) => id.replaceAll("_", " ");

function referenceGroups(refs: AgentReferences): [string, string[]][] {
  return [
    ["Passages", refs.evidence_ids],
    ["Claims", refs.claim_ids],
    ["Hypotheses", refs.gap_ids],
    ["Reviews", refs.review_ids],
    ["Reports", refs.report_id ? [refs.report_id] : []],
    ["Passports", refs.experiment_id ? [refs.experiment_id] : []],
  ];
}

function HandoffTrail({ runId, running }: { runId: string; running: boolean }) {
  const { snapshot, inspectClaim } = useWorkspace();
  const trail = useQuery({
    queryKey: ["handoffs", runId],
    queryFn: () => api<Handoff[]>(`/runs/${runId}/handoffs`),
    refetchInterval: running ? 2500 : false,
  });
  return <section className="handoff-trail" aria-label="Agent handoffs">
    <h3>Agent handoffs</h3>
    {trail.isPending ? <p>Loading handoffs…</p> : trail.isError ? <p role="alert">{errorMessage(trail.error)}</p> :
      trail.data.length === 0 ? <p>{running ? "Waiting for the first handoff." : "No handoffs were recorded for this run."}</p> :
        <ol>
          {trail.data.map(message => (
            <li key={message.id}>
              <details>
                <summary>
                  <span>{agentName(message.sender)} <span aria-hidden="true">→</span> {agentName(message.recipient)}</span>
                  <small>Round {message.retrieval_round + 1}</small>
                </summary>
                <div className="handoff-message">
                  <p className="mono">Message {message.id.slice(0, 8)} · v{message.version}</p>
                  {message.wire && <details><summary>Communication · {message.performative}</summary>
                    <h4>FIPA ACL</h4><code>{message.wire.fipa_acl}</code>
                    <h4>KQML</h4><code>{message.wire.kqml}</code></details>}
                  {message.previous_id && <p>Follows {message.previous_id.slice(0, 8)}</p>}
                  {message.constraints_revision_id && <p>Constraints revision {message.constraints_revision_id.slice(0, 8)}</p>}
                  {message.query_count > 0 && <p>{message.query_count} search queries prepared.</p>}
                  {(["inputs", "outputs"] as const).map(direction => {
                    const groups = referenceGroups(message[direction]).filter(([, ids]) => ids.length);
                    return groups.length > 0 && <div key={direction}>
                      <strong>{direction === "inputs" ? "Incoming references" : "Produced references"}</strong>
                      {groups.map(([label, ids]) => <div key={label} className="handoff-refs">
                        <span>{label}</span>
                        {ids.map(id => {
                          if (label === "Passages") {
                            return <button className="text-link" key={id} aria-label={`Open source passage ${id}`}
                              onClick={() => inspectClaim({
                                id, kind: "evidence", created: 0,
                                body: { statement: "Passage shared by the agent", evidence_ids: [id], status: "source passage", demo: snapshot.project.demo },
                              })}>{id.slice(0, 8)}</button>;
                          }
                          const claim = snapshot.claims.find(item => item.id === id);
                          return claim
                            ? <button title={String(claim.body.statement)} className="text-link mono" key={id} onClick={() => inspectClaim(claim)}>{id.slice(0, 8)}</button>
                            : <code key={id} title={id}>{id.slice(0, 8)}</code>;
                        })}
                      </div>)}
                    </div>;
                  })}
                </div>
              </details>
            </li>
          ))}
        </ol>}
  </section>;
}

export function Investigations() {
  const { snapshot, openModal, notify, refresh } = useWorkspace();
  const [selected, setSelected] = useState("");
  const [pending, setPending] = useState(false);
  const run = snapshot.runs.find((r) => r.id === selected) || snapshot.runs[0];
  const timeline = useQuery({
    queryKey: ["timeline", run?.id],
    queryFn: () => api<RunEvent[]>(`/runs/${run!.id}/timeline`),
    enabled: !!run,
    refetchInterval: run && activeRun(run) ? 2500 : false,
  });
  async function action(value: string) {
    if (!run) return;
    setPending(true);
    try {
      await post(`/runs/${run.id}/actions`, { action: value });
      refresh();
      notify(
        `Investigation ${value === "cancel" ? "cancelled" : "queued to resume"}.`,
      );
    } catch (e) {
      notify(errorMessage(e));
    } finally {
      setPending(false);
    }
  }
  return (
    <div className="page-enter">
      <PageTitle
        eyebrow="THE WORK BEHIND THE ANSWER"
        title="Research in motion."
        description="A visible record of every step, decision, and source along the way."
        action={
          <button className="button primary" onClick={() => openModal("run")}>
            <Plus size={16} />
            New investigation
          </button>
        }
      />
      {!run ? (
        <section className="glass">
          <Empty
            title="Your first investigation starts here"
            action={
              <button
                className="button primary"
                onClick={() => openModal("run")}
              >
                <Play size={15} />
                Start an investigation
              </button>
            }
          >
            Give the agents a question and a budget. Follow their progress as
            the evidence develops.
          </Empty>
        </section>
      ) : (
        <div className="investigation-layout">
          <section className="glass run-list">
            <SectionHead label="Investigations" count={snapshot.runs.length} />
            {snapshot.runs.map((item) => (
              <button
                key={item.id}
                className={`run-list-item ${item.id === run.id ? "selected" : ""}`}
                onClick={() => setSelected(item.id)}
              >
                <Status value={item.status} />
                <h3>{item.objective}</h3>
                <span>
                  {date(item.created)}
                  <ArrowUpRight size={14} />
                </span>
              </button>
            ))}
          </section>
          <section className="glass run-detail">
            <div className="run-detail-head">
              <Status value={run.status} />
              <span className="mono">{run.id.slice(0, 8)}</span>
            </div>
            <h2>{run.objective}</h2>
            <div className="run-budget">
              <div>
                <span>MODEL CALLS</span>
                <strong>
                  {run.usage.calls}
                  <small> / {run.budget.max_calls}</small>
                </strong>
              </div>
              <div>
                <span>TOKENS USED</span>
                <strong>{run.usage.tokens.toLocaleString()}</strong>
              </div>
              <div>
                <span>CURRENT STAGE</span>
                <strong className="stage-label">{run.stage}</strong>
              </div>
            </div>
            {run.error && <div className="error-box">{run.error}</div>}
            <HandoffTrail runId={run.id} running={activeRun(run)} />
            <div className="timeline">
              {timeline.data?.map((event) => (
                <div className="timeline-event" key={event.id}>
                  <span
                    className={`timeline-dot ${event.kind === "error" ? "error" : ""}`}
                  />
                  <div>
                    <div>
                      <span className="mono">{event.kind}</span>
                      <time>
                        {new Date(event.created * 1000).toLocaleTimeString(
                          "en",
                          {
                            hour: "2-digit",
                            minute: "2-digit",
                            second: "2-digit",
                          },
                        )}
                      </time>
                    </div>
                    <p>{event.message}</p>
                    {event.data.tokens !== undefined && (
                      <span className="event-meta">
                        {String(event.data.tokens)} tokens ·{" "}
                        {String(event.data.seconds)}s
                      </span>
                    )}
                  </div>
                </div>
              ))}
              {!timeline.data?.length && (
                <p className="subtle">Waiting for the first recorded event.</p>
              )}
            </div>
            <div className="run-controls">
              {activeRun(run) ? (
                <button
                  className="button"
                  disabled={pending}
                  onClick={() => action("cancel")}
                >
                  Cancel investigation
                </button>
              ) : run.status === "failed" ||
                (run.status === "needs_review" && !!run.error) ? (
                <button
                  className="button"
                  disabled={pending}
                  onClick={() => action("resume")}
                >
                  <Play size={15} />
                  Resume investigation
                </button>
              ) : (
                <Status value={run.status} />
              )}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
