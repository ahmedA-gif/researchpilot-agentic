import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { api, post } from "./api";
import { useWorkspace } from "./workspace";
import type { Artifact, Paper } from "./types";
import { objects, strings, text } from "./types";
import { errorMessage } from "./utils";
import { Loading, Note, PageTitle, Status } from "./ui";
import { MonitorInbox } from "./MonitorInbox";
import { Room } from "./Rooms";
import { Lab, Simulation } from "./Lab";

export function Theme() {
  const [theme, setTheme] = useState(
    document.documentElement.dataset.theme || "light",
  );
  return (
    <select
      aria-label="Color theme"
      className="theme-picker"
      value={theme}
      onChange={(e) => {
        setTheme(e.target.value);
        document.documentElement.dataset.theme = e.target.value;
        localStorage.setItem("rp-theme", e.target.value);
      }}
    >
      <option value="light">Light</option>
      <option value="dark">Dark</option>
      <option value="paper">Paper</option>
    </select>
  );
}

export function useStudio() {
  const { projectId, refresh, notify, snapshot } = useWorkspace();
  const root = "/projects/" + projectId;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const query = useQuery({
    queryKey: ["studio", projectId],
    queryFn: () => api<Artifact[]>(root + "/studio"),
    refetchInterval: snapshot.runs.some((r) =>
      ["queued", "running"].includes(r.status),
    )
      ? 3000
      : 20000,
  });
  async function save(path: string, body: unknown, success = "Saved") {
    setBusy(true);
    setError("");
    try {
      const result = await post<Artifact>(
        root + (path.startsWith("/") ? path : "/studio/" + path),
        body,
      );
      await query.refetch();
      refresh();
      notify(success);
      return result;
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  const all = (kind: string) =>
    query.data?.filter((r) => r.kind === kind) || [];
  return {
    root,
    busy,
    save,
    all,
    query,
    feedback: error ? (
      <Note>{error}</Note>
    ) : busy ? (
      <p role="status">Working…</p>
    ) : null,
    run: (task: string, prompt: string, details: object = {}) =>
      save(
        "jobs",
        { task, prompt, ...details },
        "Queued. Follow the run in Agent Activity.",
      ),
  };
}
export type Tools = ReturnType<typeof useStudio>;
type Props = { tools: Tools };
type Passage = { id: string; text: string; start: number; page: number };
type PageData = {
  passages: Passage[];
  tables: (string | null)[][][];
  image?: string;
};
function usePage(root: string, id: string, page: number) {
  return useQuery({
    queryKey: ["paper", root, id, page],
    queryFn: () =>
      api<PageData>(root + "/studio/paper/" + id + "?page=" + page),
    enabled: !!id,
  });
}
function PaperSelect({
  papers,
  id,
  change,
  label = "Paper",
}: {
  papers: Paper[];
  id: string;
  change: (id: string) => void;
  label?: string;
}) {
  return (
    <label>
      {label}
      <select value={id} onChange={(e) => change(e.target.value)}>
        <option value="">Select a paper</option>
        {papers.map((p) => (
          <option value={p.id} key={p.id}>
            {p.title}
          </option>
        ))}
      </select>
    </label>
  );
}
function Analyses({
  tools,
  task,
  insert,
}: {
  tools: Tools;
  task: string;
  insert?: (s: string) => void;
}) {
  const { inspectClaim } = useWorkspace();
  const rows = tools.all("analysis").filter((r) => r.body.task === task);
  return (
    <>
      {rows.map((row) => (
        <article className="sheet wide" key={row.id}>
          <small>
            {text(row.body.role)} ·{" "}
            {new Date(row.created * 1000).toLocaleString()} ·{" "}
            {Number(row.body.source_count)} passages ·{" "}
            {Number(row.body.image_count || 0)} page images
          </small>
          {row.body.vision_model != null && (
            <p>
              {text(row.body.vision_model)} ·{" "}
              {row.body.vision_error
                ? "Text only (" + text(row.body.vision_error) + ")"
                : "Page image analyzed"}
            </p>
          )}
          <h2>{text(row.body.title)}</h2>
          <Status value={text(row.body.verdict)} />
          {row.body.search != null && (
            <p>
              OpenAlex ·{" "}
              {text((row.body.search as Record<string, unknown>).status)}
            </p>
          )}
          {objects(row.body.sections).map((s, i) => (
            <div className="entry" key={i}>
              <h3>{text(s.heading)}</h3>
              <p>{text(s.text)}</p>
              <Status value={text(s.status)} />
              {objects(s.witnesses).map((w, j) => (
                <button
                  className="text-link"
                  key={j}
                  onClick={() =>
                    inspectClaim({
                      ...row,
                      body: {
                        statement: s.text,
                        status: s.status,
                        quote: w.quote,
                        evidence_ids: [w.evidence_id],
                        preview_index: strings(
                          (
                            row.body.evidence_quotes as Record<string, unknown>
                          )?.[text(w.evidence_id)],
                        ).indexOf(text(w.quote)),
                      },
                    })
                  }
                >
                  Inspect quote {j + 1} ↗
                </button>
              ))}
              {insert && s.status === "supported" && (
                <button
                  className="button"
                  onClick={() =>
                    insert(
                      "## " +
                        text(s.heading) +
                        "\n" +
                        text(s.text) +
                        " " +
                        objects(s.witnesses)
                          .map((w) => "[" + w.evidence_id + "]")
                          .join(" "),
                    )
                  }
                >
                  Insert cited text
                </button>
              )}
            </div>
          ))}
          {!objects(row.body.sections).length && (
            <p>No proposed statements passed verification.</p>
          )}
          {objects(row.body.withheld).length > 0 && (
            <details>
              <summary>
                {objects(row.body.withheld).length} draft statements withheld
              </summary>
              {objects(row.body.withheld).map((entry, i) => (
                <p key={i}>
                  <strong>{text(entry.heading)}</strong> · {text(entry.reason)}
                </p>
              ))}
            </details>
          )}
          <p>{text(row.body.limitations)}</p>
        </article>
      ))}
    </>
  );
}

function PagePane({
  tools,
  id,
  page,
  change,
  onPick,
  selected,
}: {
  tools: Tools;
  id: string;
  page: number;
  change: (page: number) => void;
  onPick: (p: Passage, quote: string, offset: number) => void;
  selected: string;
}) {
  const { snapshot, inspectClaim } = useWorkspace();
  const doc = snapshot.documents.find((p) => p.id === id);
  const data = usePage(tools.root, id, page);
  if (!doc) return null;
  const notes = tools
    .all("annotation")
    .filter(
      (x) => x.body.document === id && x.body.page === (doc.pages ? page : 0),
    );
  return (
    <div className="paper-pane">
      {doc.pages > 0 && (
        <div className="row">
          <button
            className="button"
            disabled={page <= 1}
            onClick={() => change(page - 1)}
          >
            Previous
          </button>
          <span>
            Page {page} / {doc.pages}
          </span>
          <button
            className="button"
            disabled={page >= doc.pages}
            onClick={() => change(page + 1)}
          >
            Next
          </button>
          <a
            className="text-link"
            target="_blank"
            rel="noreferrer"
            href={
              "/api/v1" + tools.root + "/documents/" + id + "/file#page=" + page
            }
          >
            Original ↗
          </a>
        </div>
      )}
      {data.isError ? (
        <Note>{errorMessage(data.error)}</Note>
      ) : data.isPending ? (
        <Loading />
      ) : (
        <>
          {data.data.image && (
            <details open>
              <summary>Source page</summary>
              <figure className="evidence-page-image">
                <img src={data.data.image} alt={"Page " + page} />
                {notes.flatMap((n) =>
                  objects(n.body.boxes).map((box, j) => (
                    <span
                      key={n.id + j}
                      className="page-quote-outline"
                      style={{
                        top: Number(box.top) * 100 + "%",
                        left: Number(box.left) * 100 + "%",
                        width: Number(box.width) * 100 + "%",
                        height: Number(box.height) * 100 + "%",
                      }}
                    />
                  )),
                )}
              </figure>
            </details>
          )}
          {data.data.tables.map((t, i) => (
            <details key={i} open>
              <summary>Extracted table {i + 1}</summary>
              <div className="table-scroll">
                <table>
                  <tbody>
                    {t.map((r, j) => (
                      <tr key={j}>
                        {r.map((cell, k) => (
                          <td key={k}>{cell}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          ))}
          {!data.data.passages.length && (
            <p>No readable passages on this page.</p>
          )}
          {data.data.passages.map((p) => (
            <div
              key={p.id}
              className={"passage " + (selected === p.id ? "selected" : "")}
            >
              <p
                onMouseUp={(e) => {
                  const selection = window.getSelection();
                  if (!selection?.rangeCount || selection.isCollapsed) return;
                  const range = selection.getRangeAt(0);
                  if (!e.currentTarget.contains(range.commonAncestorContainer))
                    return;
                  const before = range.cloneRange();
                  before.selectNodeContents(e.currentTarget);
                  before.setEnd(range.startContainer, range.startOffset);
                  onPick(
                    p,
                    range.toString(),
                    Array.from(before.toString()).length,
                  );
                }}
              >
                {p.text}
              </p>
              <button
                className="text-link"
                onClick={() => onPick(p, p.text, 0)}
              >
                Use passage
              </button>
              {snapshot.claims
                .filter((c) => strings(c.body.evidence_ids).includes(p.id))
                .map((c) => (
                  <button key={c.id} onClick={() => inspectClaim(c)}>
                    <Status value={text(c.body.status)} />
                  </button>
                ))}
            </div>
          ))}
          {notes.map((row) => (
            <blockquote key={row.id}>
              <small>Offset {Number(row.body.offset)}</small>
              <p>{text(row.body.quote)}</p>
              {text(row.body.note)}
            </blockquote>
          ))}
        </>
      )}
    </div>
  );
}

function Reader({ tools, compare = false }: Props & { compare?: boolean }) {
  const { snapshot, openModal, translate } = useWorkspace();
  const [params] = useSearchParams();
  const docs = snapshot.documents;
  const [ids, setIds] = useState([
    params.get("paper") || docs[0]?.id || "",
    params.get("with") || (compare ? docs[1]?.id || "" : ""),
  ]);
  const [pages, setPages] = useState([Number(params.get("page")) || 1, 1]);
  const [picks, pick] = useState<
    Record<number, { id: string; quote: string; start: number }>
  >({});
  const [active, setActive] = useState(0);
  const [note, setNote] = useState("");
  const [mode, setMode] = useState("Technical");
  const [language, setLanguage] = useState("English");
  const [focus, setFocus] = useState(false);
  const task = compare ? "contradictions" : "reader";
  const selected = Object.values(picks);
  function reset(i: number, page: number) {
    setPages(pages.map((v, j) => (i === j ? page : v)));
    const copy = { ...picks };
    delete copy[i];
    pick(copy);
  }
  return (
    <div className={"studio-grid " + (focus ? "focus-reader" : "")}>
      <div className="sheet wide">
        <div className="row">
          <button className="button" onClick={() => setFocus(!focus)}>
            {focus ? "Exit focus mode" : "Focus mode"}
          </button>
          {ids[active] && (
            <Link className="button" to={"/copilot?paper=" + ids[active]}>
              Ask this paper
            </Link>
          )}
          <button className="text-link" onClick={() => openModal("upload")}>
            Upload PDF
          </button>
        </div>
        <div className={ids[1] ? "pair" : ""}>
          {ids.map((id, i) => (
            <div key={i}>
              <PaperSelect
                papers={docs}
                id={id}
                label={i ? "Compare with" : "Primary paper"}
                change={(value) => {
                  setIds(ids.map((v, j) => (i === j ? value : v)));
                  reset(i, 1);
                }}
              />
              <PagePane
                tools={tools}
                id={id}
                page={pages[i]}
                change={(page) => reset(i, page)}
                selected={picks[i]?.id || ""}
                onPick={(p, quote, start) => {
                  setActive(i);
                  pick({ ...picks, [i]: { id: p.id, quote, start } });
                }}
              />
            </div>
          ))}
        </div>
      </div>
      <div className="sheet">
        <h2>{compare ? "Check scope and direction" : "Explain selection"}</h2>
        {!selected.length && (
          <p>Select words in the extracted text or use an entire passage.</p>
        )}
        {selected.map((p) => (
          <div key={p.id}>
            <blockquote>{p.quote.slice(0, 300)}</blockquote>
            <button
              className="text-link"
              onClick={() => translate(p.quote.slice(0, 2000))}
            >
              {p.quote.length > 2000
                ? "Translate first 2,000 characters"
                : "Translate selection"}
            </button>
          </div>
        ))}
        {!compare && (
          <>
            <label>
              Reading mode
              <select value={mode} onChange={(e) => setMode(e.target.value)}>
                {[
                  "Beginner",
                  "Technical",
                  "Critical",
                  "Reproduction",
                  "Equation walkthrough",
                  "Figure and caption",
                  "Compare tables",
                ].map((m) => (
                  <option key={m}>{m}</option>
                ))}
              </select>
            </label>
            {["Figure and caption", "Compare tables"].includes(mode) && (
              <p>
                Analysis sends up to two selected PDF pages to the configured
                vision model, including any visible annotations.
              </p>
            )}
            <label>
              Response language
              <input
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
              />
            </label>
          </>
        )}
        <button
          className="button primary"
          disabled={tools.busy || selected.length < (compare ? 2 : 1)}
          onClick={() =>
            tools.run(
              task,
              "Analyze the selected excerpts. " +
                selected.map((p) => p.quote).join("\n"),
              { passages: selected.map((p) => p.id), language, mode },
            )
          }
        >
          {compare ? "Assess contradiction" : "Explain with evidence"}
        </button>
      </div>
      <div className="sheet">
        <h2>Personal annotation</h2>
        <label>
          Note for the last selection
          <textarea
            value={note}
            rows={5}
            onChange={(e) => setNote(e.target.value)}
          />
        </label>
        <button
          className="button"
          disabled={!picks[active] || !note.trim() || tools.busy}
          onClick={async () => {
            const p = picks[active];
            if (
              await tools.save("annotation", {
                passage: p.id,
                start: p.start,
                quote: p.quote,
                note,
              })
            )
              setNote("");
          }}
        >
          Save annotation
        </button>
      </div>
      <Analyses task={task} tools={tools} />
    </div>
  );
}

function Intelligence({ tools, path }: Props & { path: string }) {
  const { snapshot } = useWorkspace();
  const task = path === "monitor" ? "impact" : path;
  const watch = tools.all("watch")[0]?.body;
  const [prompt, setPrompt] = useState(
    text(watch?.query, snapshot.project.question),
  );
  const [hours, setHours] = useState(Number(watch?.hours || 24));
  const [roles, setRoles] = useState(["technical", "statistical", "meta"]);
  const [document, setDocument] = useState("");
  const monitoring = path === "monitor";
  const review = path === "review";
  const scans = tools.all("scan");
  return (
    <div className="studio-grid">
      <section className="sheet">
        <h2>
          {monitoring
            ? "Watch a literature search"
            : review
              ? "AI review simulation"
              : "Test a contribution"}
        </h2>
        {monitoring && <MonitorInbox tools={tools} />}
        {!review &&
          !monitoring &&
          snapshot.gaps.map((g) => (
            <button
              className="text-link"
              key={g.id}
              onClick={() =>
                setPrompt(text(g.body.title) + " " + text(g.body.description))
              }
            >
              {text(g.body.title)} ↗
            </button>
          ))}
        {review && (
          <>
            <PaperSelect
              id={document}
              papers={snapshot.documents}
              change={setDocument}
              label="Manuscript from library"
            />
            <p>
              Review covers the first 12 indexed passages. Paste a specific
              section below for focused review.
            </p>
            <UploadText onLoad={setPrompt} />
          </>
        )}
        <label>
          {monitoring
            ? "Search query"
            : review
              ? "Manuscript or review instructions"
              : "Proposed contribution"}
          <textarea
            rows={review ? 10 : 5}
            maxLength={monitoring ? 500 : 30000}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
          />
        </label>
        {review && (
          <div className="pair">
            {[
              "novelty",
              "technical",
              "statistical",
              "reproducibility",
              "literature",
              "critical",
              "editorial",
              "meta",
            ].map((r) => (
              <label key={r} className="check">
                <input
                  type="checkbox"
                  checked={roles.includes(r)}
                  onChange={(e) =>
                    setRoles(
                      e.target.checked
                        ? [...roles, r]
                        : roles.filter((x) => x !== r),
                    )
                  }
                />
                {r}
              </label>
            ))}
          </div>
        )}
        {monitoring && (
          <>
            <label>
              Interval in hours
              <input
                type="number"
                min={1}
                max={720}
                value={hours}
                onChange={(e) => setHours(+e.target.value)}
              />
            </label>
            <button
              className="button"
              disabled={tools.busy}
              onClick={() =>
                tools.save("watch", {
                  query: prompt,
                  hours,
                  enabled: !watch?.enabled,
                })
              }
            >
              {watch?.enabled ? "Pause monitoring" : "Enable monitoring"}
            </button>
            <button
              className="button primary"
              disabled={tools.busy}
              onClick={() =>
                tools.save(
                  "scan",
                  { query: prompt, hours },
                  "Literature scan completed",
                )
              }
            >
              Check now
            </button>
          </>
        )}
        <button
          className="button"
          disabled={tools.busy || prompt.trim().length < 2}
          onClick={() =>
            tools.run(task, prompt, review ? { roles, document } : {})
          }
        >
          {monitoring
            ? "Reassess imported evidence"
            : review
              ? "Run review panel"
              : "Search prior art"}
        </button>
      </section>
      <section className="sheet">
        <h2>
          {monitoring
            ? "Change reports"
            : review
              ? "Review history"
              : "Search coverage"}
        </h2>
        {monitoring ? (
          <>
            <p>
              {watch?.enabled
                ? "Scanning every " + watch.hours + " hours"
                : "Automatic monitoring is off"}
            </p>
            {tools.all("scan_error")[0] && (
              <p>{text(tools.all("scan_error")[0].body.message)}</p>
            )}
            {scans.map((r) => (
              <article key={r.id} className="entry">
                <small>{new Date(r.created * 1000).toLocaleString()}</small>
                <h3>{text(r.body.query)}</h3>
                <p>
                  {Number(r.body.searched)} search results ·{" "}
                  {objects(r.body.papers).length} new ·{" "}
                  {Number(r.body.coverage)} of {Number(r.body.tracked)} research
                  items matched by terms
                </p>
                {objects(r.body.papers).map((p) => (
                  <div key={text(p.external_id)} className="entry">
                    <strong>{text(p.title)}</strong>
                    {objects(p.matches).map((m) => (
                      <p key={text(m.id)}>
                        {text(m.kind)} · {text(m.label)} ·{" "}
                        {strings(m.overlap).join(", ")}
                      </p>
                    ))}
                    <button
                      className="text-link"
                      onClick={() => {
                        const paper = { ...p };
                        delete paper.matches;
                        void tools.save(
                          "/documents/import",
                          paper,
                          "Paper added",
                        );
                      }}
                    >
                      Import for review
                    </button>
                  </div>
                ))}
              </article>
            ))}
          </>
        ) : (
          <>
            <p>
              {snapshot.documents.length} library sources ·{" "}
              {snapshot.claims.length} claims ·{" "}
              {tools.all("analysis").filter((r) => r.body.task === task).length}{" "}
              assessments
            </p>
            <p>
              {review
                ? "Reviewers work independently. The meta-reviewer consolidates their objections."
                : "Prior art combines OpenAlex candidates with matching library passages. Overlap and feasibility are qualitative."}
            </p>
          </>
        )}
        <Link className="text-link" to="/activity">
          Follow agent progress ↗
        </Link>
      </section>
      <Analyses tools={tools} task={task} />
    </div>
  );
}

function UploadText({ onLoad }: { onLoad: (v: string) => void }) {
  return (
    <label>
      Import text or Markdown
      <input
        type="file"
        accept=".txt,.md"
        onChange={async (e) => {
          const file = e.target.files?.[0];
          if (file) onLoad(await file.text());
        }}
      />
    </label>
  );
}
function Editor({ tools, twin }: Props & { twin: boolean }) {
  const { snapshot, inspectClaim } = useWorkspace();
  const kind = twin ? "profile" : "draft";
  const revisions = tools.all(kind);
  const current = revisions[0];
  const [title, setTitle] = useState(
    text(
      current?.body.title,
      twin ? "Research preferences" : snapshot.project.name,
    ),
  );
  const [body, setBody] = useState(text(current?.body.content));
  const [base, setBase] = useState(current?.id || null);
  const [style, setStyle] = useState(text(current?.body.style, "article"));
  const [section, setSection] = useState("Abstract");
  const ids = [
    ...new Set(
      Array.from(body.matchAll(/\[([A-Za-z0-9-]+)\]/g), (m) => m[1]).filter(
        (id) => id.length >= 20 || id.startsWith("example-evidence-"),
      ),
    ),
  ];
  const paragraphs = body
    .split("\n")
    .filter((line) => line.trim() && !line.startsWith("#"));
  const cited = paragraphs.filter((line) =>
    ids.some((id) => line.includes("[" + id + "]")),
  ).length;
  const append = (s: string) => setBody((v) => v + (v ? "\n\n" : "") + s);
  return (
    <div className="studio-grid">
      <div className="sheet">
        <label>
          {twin ? "Profile" : "Title"}
          <input value={title} onChange={(e) => setTitle(e.target.value)} />
        </label>
        {twin ? (
          <Link to="/learning" className="text-link">
            Learn from my notes
          </Link>
        ) : (
          <>
            <Link className="text-link" to="/firewall">
              Check the saved manuscript
            </Link>
            {tools.all("annotation").length > 0 && (
              <details>
                <summary>Insert a linked annotation</summary>
                {tools.all("annotation").map((n) => (
                  <button
                    key={n.id}
                    className="entry"
                    onClick={() =>
                      append(
                        text(n.body.note) + " [" + text(n.body.passage) + "]",
                      )
                    }
                  >
                    {text(n.body.note)} · {text(n.body.quote).slice(0, 80)}
                  </button>
                ))}
              </details>
            )}
          </>
        )}
        {!twin && (
          <>
            <UploadText onLoad={setBody} />
            <label>
              Journal layout
              <select value={style} onChange={(e) => setStyle(e.target.value)}>
                <option value="article">Article</option>
                <option value="twocolumn">Two-column article</option>
                <option value="report">Report</option>
              </select>
            </label>
          </>
        )}
        <label>
          {twin ? "Approved research context" : "Manuscript"}
          <textarea
            className="writing"
            rows={15}
            value={body}
            maxLength={twin ? 3000 : 60000}
            placeholder={
              twin
                ? "Interests, methodology, hardware, publication objectives, feedback and writing style"
                : "## Abstract"
            }
            onChange={(e) => setBody(e.target.value)}
          />
        </label>
        {!twin && (
          <p>
            {cited} / {paragraphs.length} lines have citation markers.{" "}
            {cited < paragraphs.length
              ? "Review uncited statements before sharing."
              : ""}
          </p>
        )}
        <button
          className="button primary"
          disabled={tools.busy}
          onClick={async () => {
            const revision = await tools.save("revision", {
              kind,
              title,
              content: body,
              base,
              style,
              evidence_ids: twin ? [] : ids,
            });
            if (revision) setBase(revision.id);
          }}
        >
          {twin ? "Approve memory" : "Save revision"}
        </button>
        {!twin && (
          <>
            <label>
              Writing assistance
              <select
                value={section}
                onChange={(e) => setSection(e.target.value)}
              >
                {[
                  "Abstract",
                  "Introduction",
                  "Literature review",
                  "Methodology",
                  "Discussion",
                ].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
            <button
              className="button"
              disabled={tools.busy}
              onClick={() =>
                tools.run(
                  "manuscript",
                  title +
                    " " +
                    snapshot.project.question +
                    " " +
                    body.slice(0, 5000),
                  { section, mode: style },
                )
              }
            >
              Draft verified section
            </button>
          </>
        )}
      </div>
      <div className="sheet">
        <h2>Revision history</h2>
        {revisions.map((r) => (
          <div key={r.id} className="entry">
            <button
              className="text-link"
              onClick={() => {
                setBody(text(r.body.content));
                setTitle(text(r.body.title));
                setStyle(text(r.body.style, "article"));
                setBase(current.id);
              }}
            >
              Load {new Date(r.created * 1000).toLocaleString()}
            </button>
            {!twin && (
              <div className="row">
                <a href={"/api/v1" + tools.root + "/studio/latex/" + r.id}>
                  LaTeX
                </a>
                {["bib", "pdf", "md"].map((fmt) => (
                  <a
                    key={fmt}
                    href={
                      "/api/v1" +
                      tools.root +
                      "/artifacts/" +
                      r.id +
                      "?format=" +
                      fmt
                    }
                  >
                    {fmt === "bib" ? "BibTeX" : fmt.toUpperCase()}
                  </a>
                ))}
              </div>
            )}
          </div>
        ))}
        {twin ? (
          <>
            <p>
              Approved context guides future runs. Earlier runs keep their saved
              preferences.
            </p>
            <h3>Research history</h3>
            {[
              ...snapshot.gaps.filter((g) => g.decision === "reject"),
              ...snapshot.experiments,
            ].map((r) => (
              <button
                className="text-link"
                key={r.id}
                onClick={() =>
                  append(
                    (r.kind === "gap"
                      ? "Rejected direction · "
                      : "Experiment · ") + text(r.body.title),
                  )
                }
              >
                {text(r.body.title)} +
              </button>
            ))}
          </>
        ) : (
          <>
            <h3>Verified findings</h3>
            {snapshot.claims
              .filter((c) => c.body.status === "supported")
              .map((c) => (
                <div className="entry" key={c.id}>
                  <button className="text-link" onClick={() => inspectClaim(c)}>
                    {text(c.body.statement)}
                  </button>
                  <button
                    className="button"
                    onClick={() =>
                      append(
                        text(c.body.statement) +
                          " " +
                          strings(c.body.evidence_ids)
                            .map((id) => "[" + id + "]")
                            .join(" "),
                      )
                    }
                  >
                    Cite finding
                  </button>
                </div>
              ))}
          </>
        )}
      </div>
      {!twin && <Analyses tools={tools} task="manuscript" insert={append} />}
    </div>
  );
}

function Activity({ tools, usage }: Props & { usage: boolean }) {
  const { snapshot } = useWorkspace();
  const [rate, setRate] = useState(0);
  const total = snapshot.runs.reduce((sum, r) => sum + r.usage.tokens, 0);
  const max = Math.max(1, ...snapshot.runs.map((r) => r.usage.tokens));
  return (
    <div className="studio-grid">
      <section className="sheet">
        <h2>{usage ? "Token usage" : "Investigation ledger"}</h2>
        {snapshot.runs.map((r) => (
          <div className="entry" key={r.id}>
            <strong>{r.objective}</strong>
            <p>
              {r.stage} · {r.usage.calls} calls ·{" "}
              {r.usage.tokens.toLocaleString()} tokens
            </p>
            <progress value={r.usage.tokens} max={max} />
            <Status value={r.status} />
            {r.error && <Note>{r.error}</Note>}
          </div>
        ))}
        <Link to="/investigations" className="text-link">
          Inspect handoffs and timeline ↗
        </Link>
      </section>
      <section className="sheet">
        <h2>{usage ? "Cost estimate" : "Search latency"}</h2>
        {usage && (
          <>
            <label>
              Blended rate per million tokens (USD)
              <input
                type="number"
                min="0"
                value={rate}
                onChange={(e) => setRate(+e.target.value)}
              />
            </label>
            <p>
              {total.toLocaleString()} tokens ·{" "}
              {rate > 0
                ? "$" + ((total * rate) / 1e6).toFixed(4)
                : "Enter a rate to estimate cost"}
            </p>
          </>
        )}
        {tools.all("retrieval_metrics").map((r) => (
          <p key={r.id}>
            {text(r.body.strategy)} · {Number(r.body.milliseconds)} ms ·{" "}
            {Number(r.body.vectors)} vectors
          </p>
        ))}
      </section>
    </div>
  );
}

export function MapExplorer() {
  const tools = useStudio();
  const { snapshot } = useWorkspace();
  const [topic, setTopic] = useState("");
  const [year, setYear] = useState("");
  const meta = tools.all("metadata").map((r) => r.body);
  const tags = (p: Paper) => {
    const data = meta.find((m) => m.document_id === p.id);
    return [
      ...strings(data?.topics),
      ...strings(data?.institutions),
      ...p.authors,
    ];
  };
  const topics = [...new Set(snapshot.documents.flatMap(tags))].sort();
  const years = [
    ...new Set(snapshot.documents.map((p) => p.year).filter(Boolean)),
  ].sort((a, b) => Number(a) - Number(b));
  const tagged = snapshot.documents.filter(
    (p) => !topic || tags(p).includes(topic),
  );
  const counts = years.map((y) => tagged.filter((p) => p.year === y).length);
  const recent = years[years.length - 1];
  const emerging = [...new Set(meta.flatMap((m) => strings(m.topics)))]
    .map((name) => {
      const byYear = snapshot.documents.filter((p) => tags(p).includes(name));
      return {
        name,
        latest: byYear.filter((p) => p.year === recent).length,
        older: byYear.filter((p) => Number(p.year) < Number(recent)).length,
      };
    })
    .filter((t) => t.latest > 0 && !t.older && years.length > 1)
    .slice(0, 6);

  const papers = snapshot.documents.filter(
    (p) =>
      (!topic || tags(p).includes(topic)) && (!year || String(p.year) === year),
  );
  return (
    <section className="studio sheet explorer">
      <h2>Knowledge Map</h2>
      <div className="row">
        <select
          aria-label="Topic, author or institution"
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
        >
          <option value="">All topics, authors and institutions</option>
          {topics.map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
        <button className="button" onClick={() => setYear("")}>
          All years
        </button>
      </div>
      {years.length > 0 && (
        <div className="publication-timeline" aria-label="Publication timeline">
          {years.map((y, i) => (
            <button
              aria-pressed={String(y) === year}
              key={y}
              onClick={() => setYear(String(y))}
            >
              <span>{counts[i]}</span>
              <i
                style={{
                  height: Math.max(
                    1,
                    (60 * counts[i]) / Math.max(1, ...counts),
                  ),
                }}
              />
              {y}
            </button>
          ))}
        </div>
      )}
      {emerging.length > 0 && (
        <div className="row">
          <small>First seen in this library in {recent}</small>
          {emerging.map((t) => (
            <button
              key={t.name}
              className="text-link"
              onClick={() => {
                setYear(String(recent));
                setTopic(t.name);
              }}
            >
              {t.name} · {t.latest}
            </button>
          ))}
        </div>
      )}

      <details>
        <summary>{papers.length} publications · explore relationships</summary>
        {papers.map((p) => {
          const m = meta.find((x) => x.document_id === p.id);
          const refs = meta.filter((x) =>
            strings(m?.references).includes(text(x.external_id)),
          );
          return (
            <div key={p.id} className="entry">
              <Link className="text-link" to={"/reader?paper=" + p.id}>
                {p.title}
              </Link>
              <p>{tags(p).join(" · ")}</p>
              {refs.map((ref) => (
                <Link
                  className="text-link"
                  key={text(ref.document_id)}
                  to={"/reader?paper=" + p.id + "&with=" + ref.document_id}
                >
                  Compare cited work ·{" "}
                  {
                    snapshot.documents.find((x) => x.id === ref.document_id)
                      ?.title
                  }
                </Link>
              ))}
            </div>
          );
        })}
      </details>
      <button
        className="button"
        disabled={!papers.length || tools.busy}
        onClick={() =>
          tools.save(
            "/runs",
            {
              objective: (
                "Investigate connections and unresolved gaps in " +
                topic +
                " " +
                year +
                " " +
                papers.map((p) => p.title).join(" / ")
              ).slice(0, 3000),
            },
            "Investigation queued",
          )
        }
      >
        Investigate cluster
      </button>
      {tools.feedback}
    </section>
  );
}

export function Studio({ path, title }: { path: string; title: string }) {
  const tools = useStudio();
  const { snapshot, projectId } = useWorkspace();
  return (
    <div className="studio page-enter">
      <PageTitle eyebrow={snapshot.project.name} title={title} />
      {tools.feedback}
      {tools.query.isError ? (
        <Note>{errorMessage(tools.query.error)}</Note>
      ) : tools.query.isPending ? (
        <Loading />
      ) : path === "reader" || path === "contradictions" ? (
        <Reader tools={tools} compare={path === "contradictions"} />
      ) : path === "manuscripts" || path === "twin" ? (
        <Editor tools={tools} twin={path === "twin"} />
      ) : path === "activity" || path === "usage" ? (
        <Activity tools={tools} usage={path === "usage"} />
      ) : path === "experiments" ? (
        <Lab tools={tools} />
      ) : path === "simulation" ? (
        <Simulation tools={tools} />
      ) : ["team", "collections", "requests"].includes(path) ? (
        <Room pid={projectId} path={path} papers={snapshot.documents} />
      ) : (
        <Intelligence tools={tools} path={path} />
      )}
    </div>
  );
}
