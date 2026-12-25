import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Play, Pause, Volume2 } from "lucide-react";
import { api } from "./api";
import { useWorkspace } from "./workspace";
import { useStudio, type Tools } from "./Studio";
import { objects, text, type Evidence, type Artifact } from "./types";
import { PageTitle, Status, Loading, Note } from "./ui";
import { Room } from "./Rooms";
import { PDFPage } from "./dialogs/EvidenceModal";
import { Dictate, useSpeaker, locales } from "./voice";
import { Horizon } from "./Horizon";
import { Universe } from "./Universe";
import { SlideStudio } from "./SlideStudio";
import "./frontier.css";

export const destinations = [
  ["/missions", "Research Studio"],
  ["/copilot", "Research Copilot Live"],
  ["/firewall", "Scientific Claim Firewall"],
  ["/defense", "Thesis Defense Simulator"],
  ["/timeline", "Research Time Machine"],
  ["/radar", "Research Opportunity Radar"],
  ["/detective", "Reproducibility Detective"],
  ["/slides", "Paper-to-Presentation Studio"],
  ["/learning", "Personal Research Twin"],
  ["/supervisor", "Supervisor Workspace"],
  ["/universe", "3D Knowledge Universe"],
] as const;
const descriptions = [
  "Choose a task. Each tool works inside this project.",
  "Ask a paper a question and hear the passage behind the answer.",
  "Check each sentence against original passages and an independent audit.",
  "Practice a viva with examiners who challenge your reasoning.",
  "Follow the evidence across years and test apparent disagreements.",
  "Turn gaps into questions, baselines and dataset leads.",
  "Check data access, methods, missing parameters and inconsistencies.",
  "Build a talk from audited statements with links back to the papers.",
  "Review learning patterns before approving future research preferences.",
  "Replay shared evidence, compare revisions and track milestones.",
  "Rotate a living map of authors, papers, claims and questions.",
];

function Catalog() {
  const { snapshot } = useWorkspace();
  return (
    <>
      <div className="mission-grid">
        {destinations.slice(1).map(([path, label], i) => (
          <Link
            key={path}
            className={"mission m" + i}
            to={path}
            style={{ animationDelay: i * 34 + "ms" }}
          >
            {i === 0 && <Horizon />}
            <span>
              {String(i + 1).padStart(2, "0")} <ArrowUpRight size={19} />
            </span>
            <h2>{label}</h2>
            <p>{descriptions[i + 1]}</p>
          </Link>
        ))}
      </div>
      <div className="mission-foot">
        {snapshot.documents.length} sources in this project{" "}
        <Link to="/supervisor">Shared Evidence Replay ↗</Link>
        <Link to="/library">Library ↗</Link>
        <Link to="/monitor">Literature monitor ↗</Link>
        <Link to="/manuscripts">Manuscripts ↗</Link>
      </div>
    </>
  );
}
export function Frontier({ tool }: { tool: string }) {
  const tools = useStudio();
  const { snapshot, projectId } = useWorkspace();
  const i = destinations.findIndex(([path]) => path === "/" + tool);
  return (
    <div className="studio page-enter frontier">
      {i > 0 && (
        <Link className="back-studio" to="/missions">
          ← Research studio
        </Link>
      )}
      <PageTitle
        eyebrow={snapshot.project.name}
        title={destinations[i][1]}
        description={descriptions[i]}
      />
      {tools.feedback}
      {tool === "missions" ? (
        <Catalog />
      ) : tool === "supervisor" ? (
        <>
          <Link className="text-link" to="/team">
            Manage team invitations ↗
          </Link>
          <Room pid={projectId} path="supervisor" papers={snapshot.documents} />
        </>
      ) : tool === "universe" ? (
        <Universe />
      ) : tools.query.isPending ? (
        <Loading />
      ) : tools.query.isError ? (
        <Note>Could not load this project. Reload to retry.</Note>
      ) : tool === "slides" ? (
        <SlideStudio tools={tools} />
      ) : (
        <Session tool={tool} tools={tools} />
      )}
    </div>
  );
}

function Reference({
  refData,
  word,
}: {
  refData: Record<string, unknown>;
  word: number;
}) {
  const { projectId } = useWorkspace();
  const eid = text(refData.evidence_id),
    quote = text(refData.quote);
  const { data } = useQuery({
    queryKey: ["source", projectId, eid],
    queryFn: () => api<Evidence>("/projects/" + projectId + "/evidence/" + eid),
  });
  const start = data?.text.indexOf(quote) ?? -1;
  const exact =
    start >= 0 &&
    start === data?.text.lastIndexOf(quote) &&
    quote.length <= 600;
  return (
    <article className="turn-source">
      <Link
        to={
          "/reader?paper=" +
          refData.paper +
          "&page=" +
          (Number(refData.page) || 1)
        }
      >
        {text(refData.title)} ·{" "}
        {refData.page ? "p. " + refData.page : "Abstract"} ↗
      </Link>
      <blockquote>
        {Array.from(quote.matchAll(/\S+\s*/gu), (m) => (
          <span
            key={m.index}
            className={
              word >= m.index && word < m.index + m[0].length
                ? "reading-word"
                : ""
            }
          >
            {m[0]}
          </span>
        ))}
      </blockquote>
      {data?.document?.filename &&
        (exact ? (
          <PDFPage
            projectId={projectId}
            evidenceId={eid}
            quoteIndex={0}
            location={{
              start,
              end: start + quote.length,
              quote,
              matched: [],
              total: 0,
            }}
          />
        ) : (
          <small>
            Location is ambiguous or too long. Open the paper to inspect it.
          </small>
        ))}
    </article>
  );
}

export function TurnCard({
  row,
  read,
  word = -1,
}: {
  row: Artifact;
  read?: () => void;
  word?: number;
}) {
  const r = row.body;
  return (
    <article className="turn-card">
      <div className="row">
        <Status value={text(r.status)} />
        <small>{Number(r.source_count)} passages checked</small>
        {read && (
          <button className="text-link" onClick={read}>
            <Volume2 size={15} /> Replay
          </button>
        )}
      </div>
      <h3>{text(r.title)}</h3>
      <p dir="auto">{text(r.answer)}</p>
      {text(r.audit) && <blockquote>{text(r.audit)}</blockquote>}
      {objects(r.parts).map((part, i) => (
        <div key={i} className="part">
          <Status value={text(part.status)} /> {text(part.part)}
        </div>
      ))}
      {text(r.next_step) && <p className="next-step">{text(r.next_step)}</p>}
      {objects(r.refs).map((ref, i) => (
        <Reference key={i} refData={ref} word={i === 0 ? word : -1} />
      ))}
      {r.task === "radar" && (
        <>
          <h4>Dataset leads</h4>
          {objects(r.datasets).map((d) => (
            <a
              key={text(d.name)}
              className="text-link"
              href={text(d.url)}
              target="_blank"
              rel="noreferrer"
            >
              {text(d.name)} · {d.gated ? "restricted" : "check license"} ↗
            </a>
          ))}
          {!objects(r.datasets).length && (
            <p>
              {!r.dataset_query && r.catalog_available === undefined
                ? "Public catalog search was off."
                : r.catalog_available
                  ? "No matching catalog entries. Try a shorter topic."
                  : "Dataset catalog unavailable. Availability remains unknown."}
            </p>
          )}
          <Link className="text-link" to="/novelty">
            Search prior art ↗
          </Link>
        </>
      )}
    </article>
  );
}
function Session({ tool, tools }: { tool: string; tools: Tools }) {
  const { snapshot: s, openModal } = useWorkspace();
  const [params] = useSearchParams();
  const docs = [...s.documents].sort((a, b) => a.year - b.year);
  const task = tool === "learning" ? "twin" : tool;
  const [doc, setDoc] = useState(
    params.get("paper") ||
      (["copilot", "detective", "timeline"].includes(task)
        ? docs[0]?.id || ""
        : ""),
  );
  const [year, setYear] = useState(Math.max(0, docs.length - 1));
  const [playing, play] = useState(false);
  const [role, setRole] = useState("methods");
  const [datasetQuery, setDatasetQuery] = useState("");
  const [consent, allow] = useState(false);
  const [memory, edit] = useState(text(tools.all("profile")[0]?.body.content));
  const draft = tools.all("draft")[0];
  const [prompt, setPrompt] = useState(
    task === "firewall"
      ? text(draft?.body.content)
      : task === "copilot"
        ? ""
        : task === "detective"
          ? "Which details prevent an independent replication?"
          : task === "timeline"
            ? "Compare the methods and results between these papers."
            : task === "twin"
              ? memory
              : s.project.question,
  );
  const [lang, language] = useState("English");
  const [parent, follow] = useState("");
  const [count, progress] = useState("");
  const [selected, select] = useState("");
  const [word, highlight] = useState(-1);
  const [live, auto] = useState(false);
  const [working, work] = useState(false);
  const stop = useRef(false);
  const speaker = useSpeaker();
  const past = tools
    .all("session_turn")
    .filter(
      (r) =>
        r.body.task === task &&
        r.body.document === doc &&
        (task !== "timeline" || r.body.compare === docs[year]?.id),
    );
  const current = past.find((r) => r.id === selected) || past[0];
  const conversation = ["copilot", "defense"].includes(task);
  const locked = working || tools.busy;
  useEffect(() => {
    stop.current = false;
    return () => {
      stop.current = true;
    };
  }, []);
  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(() => {
      setYear((y) => (y >= docs.length - 1 ? 0 : y + 1));
    }, 1700);
    return () => clearInterval(timer);
  }, [playing, docs.length]);
  function read(row: Artifact, force = false) {
    const body = row.body;
    const opening = [text(body.answer), text(body.next_step)]
      .filter(Boolean)
      .join(" ");
    const quote = text(objects(body.refs)[0]?.quote);
    const prefix = opening + " ";
    highlight(-1);
    speaker.speak(
      prefix + quote,
      lang,
      (index) => highlight(index - prefix.length),
      force,
    );
  }
  async function submit(value = prompt) {
    if (locked || (task === "twin" && !consent)) return;
    const sentences =
      task === "firewall"
        ? value
            .replace(
              /([.!?])\s*((?:\[[\w-]+\][ \t]*)+)/g,
              (_, punct, ids) => " " + ids.trim() + punct + " ",
            )
            .split(/\n+/)
            .filter((v) => !v.startsWith("#"))
            .flatMap((v) =>
              Array.from(
                new Intl.Segmenter(undefined, {
                  granularity: "sentence",
                }).segment(v),
                (x) => x.segment.trim(),
              ),
            )
            .filter((v) => v.length > 1)
        : [value.trim()];
    if (
      !sentences.length ||
      sentences.some((s) => s.length < 2 || s.length > 3000) ||
      sentences.length > 20
    ) {
      progress("Use 1–20 sentences, each between 2 and 3,000 characters.");
      return;
    }
    stop.current = false;
    work(true);
    play(false);
    speaker.stop();
    highlight(-1);
    try {
      for (const [index, line] of sentences.entries()) {
        if (stop.current) break;
        progress("Checking " + (index + 1) + " of " + sentences.length);
        const row = await tools.save(
          "turn",
          {
            task,
            prompt: line,
            document: doc,
            role,
            language: lang,
            compare: task === "timeline" ? docs[year]?.id : "",
            parent: conversation ? parent : "",
            consent,
            dataset_query: task === "radar" ? datasetQuery.trim() : "",
          },
          "Agent response saved",
        );
        if (!row) {
          progress("Stopped. Earlier results are saved in history.");
          break;
        }
        if (stop.current) break;
        select(row.id);
        if (conversation) {
          follow(row.id);
          setPrompt("");
          read(row);
        }
        if (task === "twin") {
          edit(text(row.body.answer));
          allow(false);
        }
        progress(
          sentences.length > 1
            ? index + 1 + " of " + sentences.length + " checked"
            : "",
        );
      }
    } finally {
      work(false);
    }
  }
  const labels: Record<string, string> = {
    firewall: "Check sentences",
    defense: parent ? "Submit answer" : "Start defense",
    copilot: "Ask paper",
    timeline: "Compare papers",
    detective: "Audit methods",
    radar: "Assess opportunity",
    twin: "Suggest preferences",
  };
  const canAsk = task === "twin" || docs.length > 0;
  const timeline = task === "timeline";
  const currentPaper = docs[year];
  const saveProfile = async (value: string) => {
    const saved = await tools.save(
      "revision",
      {
        kind: "profile",
        title: "Research preferences",
        content: value,
        base: tools.all("profile")[0]?.id || null,
      },
      value ? "Preferences approved" : "Preferences cleared",
    );
    if (saved) {
      edit(value);
      allow(false);
    }
  };
  return (
    <>
      {timeline && docs.length > 0 && (
        <div className="time-strip">
          <span key={year}>{currentPaper.year || "Undated"}</span>
          <div>
            <strong>{currentPaper.title}</strong>
            <input
              aria-label="Publication timeline"
              type="range"
              min="0"
              max={docs.length - 1}
              value={year}
              onChange={(e) => {
                play(false);
                setYear(+e.target.value);
              }}
            />
            <small>
              {year + 1} of {docs.length} · {docs[0].year || "?"} —{" "}
              {docs.at(-1)?.year || "?"}
            </small>
          </div>
          <button
            className="button"
            disabled={docs.length < 2 || locked}
            onClick={() => play(!playing)}
          >
            {playing ? <Pause size={16} /> : <Play size={16} />}
            {playing ? "Pause" : "Play"}
          </button>
        </div>
      )}
      <div className="studio-grid">
        <section className="sheet">
          {!canAsk && (
            <>
              <p>
                Add a paper with an abstract or a searchable PDF to use this
                tool.
              </p>
              <button className="button" onClick={() => openModal("upload")}>
                Upload PDF
              </button>
            </>
          )}
          {task !== "twin" && (
            <label>
              {timeline ? "Compare against" : "Source"}
              <select
                disabled={locked}
                value={doc}
                onChange={(e) => {
                  speaker.stop();
                  setDoc(e.target.value);
                  follow("");
                  select("");
                }}
              >
                {!["copilot", "timeline", "detective"].includes(task) && (
                  <option value="">Project library</option>
                )}
                {docs.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.year || "—"} · {p.title}
                  </option>
                ))}
              </select>
            </label>
          )}
          {timeline && (
            <>
              <p>
                Use the slider to choose a second paper. A direct conflict
                requires comparable scope and opposing evidence.
              </p>
              <Link className="text-link" to="/contradictions">
                Compare handpicked passages ↗
              </Link>
            </>
          )}
          {task === "defense" && (
            <label>
              Examiner
              <select value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="methods">Methods</option>
                <option value="findings">Findings</option>
                <option value="decisions">Research decisions</option>
              </select>
            </label>
          )}
          {task === "firewall" && (
            <p>
              {draft
                ? "Loaded your latest saved draft. "
                : "Paste a paragraph to begin. "}
              Up to 20 sentences per pass. A bracketed passage ID restricts the
              check to the cited evidence. Other sentences use library
              retrieval.
            </p>
          )}
          {task === "radar" && (
            <div className="hints">
              {s.gaps
                .filter((g) => !g.superseded)
                .slice(0, 5)
                .map((g) => (
                  <button
                    key={g.id}
                    onClick={() => setPrompt(text(g.body.title))}
                  >
                    {text(g.body.title)}
                  </button>
                ))}
            </div>
          )}
          {task === "radar" && (
            <label>
              Public dataset keywords (optional)
              <input
                maxLength={100}
                placeholder="e.g. information retrieval"
                value={datasetQuery}
                onChange={(e) => setDatasetQuery(e.target.value)}
              />
              <small>
                Only these keywords go to Hugging Face. Leave blank to skip the
                catalog.
              </small>
            </label>
          )}
          {task === "twin" && (
            <label>
              <input
                type="checkbox"
                checked={consent}
                onChange={(e) => allow(e.target.checked)}
              />{" "}
              Analyze up to 60 recent project records once, including notes,
              exam responses and unresolved claims. Save the suggestion for my
              review.
            </label>
          )}
          <label>
            {task === "firewall"
              ? "Manuscript sentences"
              : task === "twin"
                ? "Skills and study goals"
                : task === "radar"
                  ? "Topic or candidate gap"
                  : task === "defense" && parent
                    ? "Your reply"
                    : "Research prompt"}
            <textarea
              rows={task === "firewall" ? 11 : 4}
              value={prompt}
              disabled={locked}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder={
                conversation ? "Ask about the study…" : "Enter your focus"
              }
            />
          </label>
          {conversation && (
            <>
              <label>
                Conversation language
                <select value={lang} onChange={(e) => language(e.target.value)}>
                  {Object.keys(locales).map((k) => (
                    <option key={k}>{k}</option>
                  ))}
                </select>
              </label>
              {speaker.control}
              <div className="row">
                <Dictate
                  key={String(locked)}
                  lang={lang}
                  stop={speaker.stop}
                  receive={(v) => {
                    setPrompt(v);
                    if (live) void submit(v);
                  }}
                />
                <label>
                  <input
                    type="checkbox"
                    checked={live}
                    onChange={(e) => auto(e.target.checked)}
                  />{" "}
                  Send on speech end
                </label>
              </div>
              <small>
                Browser speech services may process audio. Each submitted turn
                sends selected source text to NVIDIA and is saved in your
                project.
              </small>
              {parent && (
                <button
                  className="text-link"
                  onClick={() => {
                    follow("");
                    setPrompt("");
                    speaker.stop();
                  }}
                >
                  Start new conversation
                </button>
              )}
            </>
          )}
          <button
            className="button primary"
            disabled={
              locked ||
              !canAsk ||
              prompt.trim().length < 2 ||
              (task === "twin" && !consent) ||
              (timeline && (!currentPaper || currentPaper.id === doc))
            }
            onClick={() => submit()}
          >
            {locked ? "Working…" : labels[task]}
          </button>
          {count && <p role="status">{count}</p>}
          {working && task === "firewall" && (
            <button
              className="text-link"
              onClick={() => {
                stop.current = true;
                progress("Stopping after this sentence");
              }}
            >
              Stop after this sentence
            </button>
          )}
          {task === "twin" && (
            <>
              <label>
                Proposed context
                <textarea
                  rows={6}
                  maxLength={3000}
                  value={memory}
                  onChange={(e) => edit(e.target.value)}
                />
              </label>
              <p>
                Only approved context guides future investigations. Clearing it
                keeps earlier revisions in your history.
              </p>
              <button
                className="button"
                disabled={!memory.trim() || locked}
                onClick={() => saveProfile(memory)}
              >
                Approve for future runs
              </button>
              <button
                className="text-link"
                disabled={locked}
                onClick={() => saveProfile("")}
              >
                Clear active memory
              </button>
            </>
          )}
        </section>
        <section className="sheet">
          <h2>{conversation ? "Conversation" : "Review results"}</h2>
          {working && (
            <div className="agent-progress" role="status">
              Retrieving passages and checking the response…
            </div>
          )}
          {current ? (
            <TurnCard
              key={current.id}
              row={current}
              read={
                conversation && speaker.available
                  ? () => read(current, true)
                  : undefined
              }
              word={speaker.speaking ? word : -1}
            />
          ) : (
            <p>
              Results and their source links appear here. Assess model
              suggestions before use.
            </p>
          )}
          {past.map((r) => (
            <button
              className="turn-history"
              key={r.id}
              onClick={() => {
                speaker.stop();
                select(r.id);
                if (conversation) follow(r.id);
              }}
            >
              <Status value={text(r.body.status)} />
              {text(r.body.prompt).slice(0, 130)}
            </button>
          ))}
        </section>
      </div>
    </>
  );
}
