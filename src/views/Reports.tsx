import { useState } from "react";
import { ArrowDownToLine } from "lucide-react";
import { text, strings } from "../types";
import { date } from "../utils";
import { Empty, Markdown, PageTitle, Status } from "../ui";
import { useWorkspace } from "../workspace";

export function Reports() {
  const { snapshot, projectId, inspectClaim } = useWorkspace();
  const [tab, setTab] = useState<"reports" | "experiments">("reports");
  const [selected, setSelected] = useState("");
  const items = snapshot[tab];
  const item = items.find((r) => r.id === selected) || items[0];
  const citedClaims = strings(item?.body.claim_ids)
    .map(id => snapshot.claims.find(claim => claim.id === id))
    .filter(claim => claim !== undefined);
  return (
    <div className="page-enter">
      <PageTitle
        eyebrow="FROM EVIDENCE TO UNDERSTANDING"
        title="Findings, thoughtfully assembled."
        description="Versioned reports and experiment proposals, with their uncertainties intact."
      />
      <div className="tabs">
        <button
          className={tab === "reports" ? "active" : ""}
          onClick={() => {
            setTab("reports");
            setSelected("");
          }}
        >
          Research reports<span>{snapshot.reports.length}</span>
        </button>
        <button
          className={tab === "experiments" ? "active" : ""}
          onClick={() => {
            setTab("experiments");
            setSelected("");
          }}
        >
          Experiment passports<span>{snapshot.experiments.length}</span>
        </button>
      </div>
      {item ? (
        <section className="glass report-panel">
          <div className="report-toolbar">
            <select
              aria-label="Choose artifact"
              value={item.id}
              onChange={(e) => setSelected(e.target.value)}
            >
              {items.map((artifact) => (
                <option key={artifact.id} value={artifact.id}>
                  {text(
                    artifact.body.title,
                    text(artifact.body.hypothesis, "Research artifact"),
                  )}
                </option>
              ))}
            </select>
            <div className="button-group">
              <a
                className="button small"
                href={`/api/v1/projects/${projectId}/artifacts/${item.id}?format=${tab === "reports" ? "md" : "json"}`}
              >
                <ArrowDownToLine size={15} />
                {tab === "reports" ? "Markdown" : "JSON"}
              </a>
              <a
                className="button small"
                href={`/api/v1/projects/${projectId}/artifacts/${item.id}?format=pdf`}
              >
                <ArrowDownToLine size={15} />
                PDF
              </a>
              {tab === "reports" && (
                <a className="button small" href={`/api/v1/projects/${projectId}/artifacts/${item.id}?format=bib`}>
                  <ArrowDownToLine size={15} />BibTeX
                </a>
              )}
            </div>
          </div>
          <div className="report-paper">
            <div className="report-masthead">
              <span>
                RESEARCHPILOT /{" "}
                {tab === "reports"
                  ? "RESEARCH REPORT"
                  : "REPRODUCIBILITY PASSPORT"}
              </span>
              <span>{date(item.created)}</span>
            </div>
            {tab === "reports" ? (
              <Markdown
                content={text(
                  item.body.markdown,
                  "This report has no text content yet.",
                )}
              />
            ) : (
              <>
                <h1>{text(item.body.hypothesis, "Experiment proposal")}</h1>
                <Status value={text(item.body.status, "proposal")} />
                {[
                  "datasets",
                  "baselines",
                  "metrics",
                  "protocol",
                  "unresolved",
                ].map((field) => (
                  <section className="passport-section" key={field}>
                    <h3>{field.replaceAll("_", " ")}</h3>
                    {strings(item.body[field]).length ? (
                      <ul>
                        {strings(item.body[field]).map((value, i) => (
                          <li key={i}>{value}</li>
                        ))}
                      </ul>
                    ) : (
                      <p>Not yet specified.</p>
                    )}
                  </section>
                ))}
                <section className="passport-section">
                  <h3>Compute</h3>
                  <p>
                    {text(
                      item.body.compute,
                      "Resource requirements need review.",
                    )}
                  </p>
                </section>
              </>
            )}
            {citedClaims.length > 0 && <section className="passport-section">
              <h3>Inspect cited evidence</h3>
              <ul>{citedClaims.map((claim, index) => <li key={claim.id}>
                <button className="text-link" onClick={() => inspectClaim(claim)}>
                  {tab === "reports" ? `[${index + 1}] ` : ""}{text(claim.body.statement)}
                </button>
              </li>)}</ul>
            </section>}
            <div className="report-end">
              END OF {tab === "reports" ? "REPORT" : "PROPOSAL"}
              <span />
              EVIDENCE SNAPSHOT · {item.id.slice(0, 8)}
            </div>
          </div>
        </section>
      ) : (
        <section className="glass">
          <Empty
            title={
              tab === "reports"
                ? "Good findings take a little investigation"
                : "Turn a research direction into a proposal"
            }
          >
            {tab === "reports"
              ? "Complete an investigation to produce an evidence-linked report."
              : "Approve a research gap to generate a reproducibility passport with datasets, baselines, and unresolved requirements."}
          </Empty>
        </section>
      )}
    </div>
  );
}
