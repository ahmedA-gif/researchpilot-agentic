import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { errorMessage } from "../utils";
import { Badge, Loading, Note, PageTitle, SectionHead } from "../ui";
import { useWorkspace } from "../workspace";

export function Settings() {
  const { snapshot, projectId } = useWorkspace();
  const models = useQuery({
    queryKey: ["models"],
    queryFn: () => api<Record<string, unknown>>("/system/models"),
  });
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => api<Record<string, unknown>>("/system/health"),
  });
  return (
    <div className="page-enter">
      <PageTitle
        eyebrow="A CONSIDERED FOUNDATION"
        title="Workspace settings."
        description="Understand the capabilities, boundaries, and state of this research environment."
      />
      <div className="settings-grid">
        <Constraints key={projectId} projectId={projectId} />
        <section className="glass settings-card">
          <SectionHead label="Research environment" />
          <div className="settings-row">
            <span>Current project</span>
            <strong>{snapshot.project.name}</strong>
          </div>
          <div className="settings-row">
            <span>Research pipeline</span>
            <strong>Plan → discover → verify → challenge</strong>
          </div>
          <div className="settings-row">
            <span>Research approval</span>
            <strong>Human-reviewed directions</strong>
          </div>
          <div className="settings-row">
            <span>Source policy</span>
            <strong>Read-only external discovery</strong>
          </div>
        </section>
        <section className="glass settings-card">
          <SectionHead label="Model configuration" />
          <p className="settings-description">
            Model access is configured on the server. Capabilities below reflect
            the configured environment.
          </p>
          {models.isPending ? (
            <Loading label="Checking model configuration…" />
          ) : models.isError ? (
            <Note>{errorMessage(models.error)}</Note>
          ) : (
            <ConfigValues value={models.data || {}} />
          )}
        </section>
        <section className="glass settings-card">
          <SectionHead label="Service status" />
          {health.isPending ? (
            <Loading label="Checking services…" />
          ) : health.isError ? (
            <Note>{errorMessage(health.error)}</Note>
          ) : (
            <ConfigValues value={health.data || {}} />
          )}
        </section>
        <section className="glass settings-card principles">
          <SectionHead label="How to read the evidence" />
          <div>
            <span>01</span>
            <p>
              <strong>A citation is a starting point.</strong> Source existence
              and claim support are checked separately.
            </p>
          </div>
          <div>
            <span>02</span>
            <p>
              <strong>A gap is a hypothesis.</strong> Counter-searches help
              reveal what the initial search missed.
            </p>
          </div>
          <div>
            <span>03</span>
            <p>
              <strong>Disagreement stays visible.</strong> Independent reviews
              preserve unresolved methodological concerns.
            </p>
          </div>
        </section>
      </div>
    </div>
  );
}

type ConstraintRevision = { revision: string | null; constraints: string[] };

function Constraints({ projectId }: { projectId: string }) {
  const path = `/projects/${projectId}/constraints`;
  const cache = useQueryClient();
  const query = useQuery({ queryKey: ["constraints", projectId], queryFn: () => api<ConstraintRevision>(path) });
  const [draft, setDraft] = useState<{ text: string; revision: string | null }>();
  const mutation = useMutation({
    mutationFn: (value: NonNullable<typeof draft>) => api<ConstraintRevision>(path, {
      method: "PUT",
      body: JSON.stringify({ constraints: value.text.split("\n").map(line => line.trim()).filter(Boolean), base_revision: value.revision }),
    }),
    onSuccess: (saved) => {
      cache.setQueryData(["constraints", projectId], saved);
      setDraft(undefined);
    },
  });
  return <section className="glass settings-card">
    <SectionHead label="Research constraints" />
    <p className="settings-description">Set requirements such as publication dates, dataset exclusions, or compute limits. Each investigation records the revision it uses.</p>
    {query.isPending ? <Loading /> : query.isError ? <Note>{errorMessage(query.error)}</Note> :
      <form className="modal-form" onSubmit={(event) => { event.preventDefault(); if (draft) mutation.mutate(draft); }}>
        <label>One constraint per line
          <textarea rows={4} maxLength={10020} value={draft?.text ?? query.data.constraints.join("\n")} disabled={mutation.isPending}
            onChange={(event) => setDraft({text: event.target.value, revision: draft?.revision ?? query.data.revision})} />
        </label>
        {mutation.isError && <div role="alert" className="error-box">{errorMessage(mutation.error)} <button type="button" className="text-link" onClick={() => {setDraft(undefined); mutation.reset(); void query.refetch();}}>Reload saved constraints</button></div>}
        {mutation.isSuccess && !draft && <p role="status">Constraints saved.</p>}
        <button className="button primary" disabled={!draft || mutation.isPending}>Save constraints</button>
      </form>}
  </section>;
}

function ConfigValues({ value }: { value: Record<string, unknown> }) {
  return (
    <div className="config-values">
      {Object.entries(value).map(([key, val]) => (
        <div className="settings-row" key={key}>
          <span>{key.replaceAll("_", " ")}</span>
          {typeof val === "boolean" ? (
            <Badge tone={val ? "green" : "neutral"}>
              {val ? "Configured" : "Not configured"}
            </Badge>
          ) : typeof val === "object" && val !== null ? (
            <code>{JSON.stringify(val, null, 2)}</code>
          ) : (
            <strong>{String(val)}</strong>
          )}
        </div>
      ))}
    </div>
  );
}
