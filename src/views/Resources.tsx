import { useState } from "react";
import type { FormEvent } from "react";
import { Search, Loader2 } from "lucide-react";
import { post } from "../api";
import { text, objects } from "../types";
import { errorMessage } from "../utils";
import { Badge, Empty, ExternalLink, Note, PageTitle, Status } from "../ui";
import { useWorkspace } from "../workspace";

export function Resources() {
  const { snapshot, projectId, notify, refresh } = useWorkspace();
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  async function search(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await post(`/projects/${projectId}/resources`, { query });
      refresh();
      notify(
        "Resource discovery finished. Review each association before use.",
      );
    } catch (e) {
      notify(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  const resources = snapshot.resources.flatMap((r) =>
    Array.isArray(r.body.resources) ? objects(r.body.resources) : [r.body],
  );
  return (
    <div className="page-enter">
      <PageTitle
        eyebrow="THE MATERIALS TO GO FURTHER"
        title="From papers to practice."
        description="Discover code, models, and datasets. Verify their connection to your research."
      />
      <form className="glass resource-search" onSubmit={search}>
        <div className="search-field">
          <Search size={18} />
          <input
            aria-label="Search repositories and models"
            placeholder="A paper title, method, or research topic…"
            value={query}
            minLength={3}
            required
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <button className="button primary" disabled={busy}>
          {busy ? <Loader2 size={15} className="spin" /> : <Search size={15} />}
          Find resources
        </button>
      </form>
      <Note>
        Search matches are candidates. A repository’s license and relationship
        to a paper must be checked before an experiment is ready.
      </Note>
      <div className="resource-grid">
        {resources.map((resource, i) => (
          <article
            className="glass resource-card"
            key={`${text(resource.url)}-${i}`}
          >
            <div>
              <Badge>{text(resource.source, "Resource")}</Badge>
              <Status value={text(resource.status, "candidate")} />
            </div>
            <h2>
              <ExternalLink href={text(resource.url)}>
                {text(resource.name, "Research resource")}
              </ExternalLink>
            </h2>
            <p>{text(resource.description, "No description available.")}</p>
            <div className="resource-meta">
              <span>LICENSE</span>
              <strong>{text(resource.license, "unverified")}</strong>
            </div>
            <p className="resource-linkage">
              {text(
                resource.linkage,
                "Association with a paper requires verification.",
              )}
            </p>
          </article>
        ))}
      </div>
      {!resources.length && (
        <section className="glass">
          <Empty title="Find the work behind the paper">
            Search GitHub and Hugging Face for resources to support an
            experiment.
          </Empty>
        </section>
      )}
    </div>
  );
}
