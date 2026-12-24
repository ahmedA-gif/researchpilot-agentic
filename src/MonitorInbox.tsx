import { useState } from "react";
import { objects, text } from "./types";
import type { Tools } from "./Studio";
export function MonitorInbox({ tools }: { tools: Tools }) {
  const [view, filter] = useState("unread");
  const triage = tools.all("triage");
  const items = tools
    .all("scan")
    .flatMap((row) =>
      objects(row.body.papers).map((p) => ({
        paper: text(p.external_id),
        title: text(p.title),
        scan: row.id,
        impact: objects(p.matches).length,
      })),
    );
  const rows = items
    .filter(
      (p) =>
        (triage.find((t) => t.body.scan === p.scan && t.body.paper === p.paper)
          ?.body.choice || "unread") === view,
    )
    .sort((a, b) => b.impact - a.impact);
  return (
    <section className="digest">
      <label>
        Research inbox
        <select value={view} onChange={(e) => filter(e.target.value)}>
          {["unread", "saved", "dismissed"].map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      </label>
      <p>
        {rows.length} papers · Ordered by potential impact. Term overlap is a
        lead for review.
      </p>
      {rows.map(({ scan, paper, title, impact }) => (
        <article className="entry" key={scan + paper}>
          <strong>{title}</strong>
          <p>{impact} related research items</p>
          {["saved", "dismissed", "unread"]
            .filter((s) => s !== view)
            .map((choice) => (
              <button
                key={choice}
                className="text-link"
                disabled={tools.busy}
                onClick={() => tools.save("triage", { scan, paper, choice })}
              >
                Mark {choice}
              </button>
            ))}
        </article>
      ))}
    </section>
  );
}
