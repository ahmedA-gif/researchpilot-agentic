import { useState } from "react";
import { ArrowUpRight } from "lucide-react";
import { Modal, Status } from "./ui";
import { strings, text, type Artifact } from "./types";

export function CitationCheck({
  claims,
  inspect,
  close,
}: {
  claims: Artifact[];
  inspect: (claim: Artifact) => void;
  close: () => void;
}) {
  const [all, setAll] = useState(false);
  const current = claims.filter((c) => !c.superseded);
  const concern = (c: Artifact) =>
    c.needs_revalidation
      ? "Recheck after source changes"
      : !strings(c.body.evidence_ids).length
        ? "No linked passage"
        : text(c.body.status) !== "supported"
          ? "Check the verdict"
          : "";
  const pending = current.filter(concern);
  const rows = all ? current : pending;
  return (
    <Modal title="Citation check" onClose={close}>
      <section className="citation-check">
        <h3>
          {pending.length} of {current.length} claims need review
        </h3>
        <div className="coverage-line">
          <i
            style={{
              width:
                (current.length ? (100 * pending.length) / current.length : 0) +
                "%",
            }}
          />
        </div>
        <p>
          Based on saved verdicts and passage links. Open a claim to inspect its
          source before citing it.
        </p>
        <label>
          <input
            type="checkbox"
            checked={all}
            onChange={(e) => setAll(e.target.checked)}
          />{" "}
          Include supported claims
        </label>
        {!current.length ? (
          <p>Run an investigation to generate claims for review.</p>
        ) : !rows.length ? (
          <p>No flagged claims in this project.</p>
        ) : (
          rows.map((c) => (
            <button
              className="check-row"
              key={c.id}
              onClick={() => {
                close();
                inspect(c);
              }}
            >
              <Status value={text(c.body.status, "candidate")} />
              <span>{text(c.body.statement, "Inspect claim")}</span>
              <small>
                {concern(c) || "View evidence"} <ArrowUpRight size={14} />
              </small>
            </button>
          ))
        )}
      </section>
    </Modal>
  );
}
