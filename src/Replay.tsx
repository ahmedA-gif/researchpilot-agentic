import { useEffect, useState, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Play,
  Pause,
  SkipBack,
  SkipForward,
  Maximize2,
  Minimize2,
} from "lucide-react";
import { api, post } from "./api";
import type { Message, RoomData } from "./Rooms";
import { objects, text, type Artifact } from "./types";
import { errorMessage } from "./utils";
import { Note } from "./ui";

const groups: Record<string, string[]> = {
  Evidence: ["hypothesis", "finding", "decision", "collection"],
  Reviews: ["task", "review", "resolution"],
  Milestones: ["milestone", "feedback", "revision", "complete"],
  Discussion: ["comment", "suggestion"],
  Recaps: ["recap"],
};
function Ribbon({ position }: { position: number }) {
  return (
    <svg
      className="replay-ribbon"
      viewBox="0 0 900 240"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      {Array.from({ length: 42 }, (_, i) => (
        <path
          key={i}
          fill="none"
          stroke={i < 21 ? "#80e3cf" : "#ffd391"}
          opacity={0.14 + 0.23 * Math.sin(i * 0.15) ** 2}
          d={`M-10 ${180 + i} C 135 ${130 - i * 2},270 ${280 + i},455 ${140 + i * 1.6} S 655 ${20 + i * 5},920 ${110 - i * 2}`}
        />
      ))}
      <g style={{ transform: "translateX(" + (45 + 810 * position) + "px)" }}>
        <path d="M0 0V240" stroke="#ffdfa0" opacity=".22" />
        <circle cy="161" r="15" fill="#ffdc9d" opacity=".22" />
        <circle cy="161" r="5" fill="#ffe2b0" />
      </g>
    </svg>
  );
}

type Props = {
  room: RoomData;
  pid?: string;
  refresh: () => Promise<unknown>;
  expanded: boolean;
};
export function Replay({ room, pid, refresh, expanded }: Props) {
  const [open, toggle] = useState(expanded),
    [focus, zoom] = useState(false),
    [playing, play] = useState(false),
    [speed, rate] = useState(1),
    [filter, choose] = useState("All"),
    [selected, select] = useState("");
  const panel = useRef<HTMLElement>(null);
  const chapters = useRef<HTMLDivElement>(null);
  const closed = new Set(
    room.messages.filter((e) => e.kind === "resolution").map((e) => e.target),
  );
  const events = room.messages.filter(
    (e) => e.kind !== "revoke" && (e.kind !== "review" || closed.has(e.target)),
  );
  const list = events.filter(
    (e) => filter === "All" || groups[filter].includes(e.kind),
  );
  const index = Math.max(
    0,
    list.findIndex((e) => e.id === selected),
  );
  const scene = list[index];
  useEffect(() => {
    const container = chapters.current;
    const step = container?.querySelector<HTMLElement>('[aria-current="step"]');
    if (!container || !step) return;
    const bounds = container.getBoundingClientRect();
    const item = step.getBoundingClientRect();
    if (item.top < bounds.top || item.bottom > bounds.bottom)
      container.scrollTop += item.top - bounds.top;
  }, [scene?.id, open, focus]);
  const prior = scene && events.find((e) => e.id === scene.target);
  const previousRevision =
    scene?.kind === "revision"
      ? events
          .slice(0, events.indexOf(scene))
          .reverse()
          .find((m) => m.kind === "revision" && m.target === scene.target)
      : null;
  function jump(id: string) {
    play(false);
    choose("All");
    select(id);
  }
  useEffect(() => {
    if (!playing || !scene) return;
    const timer = setTimeout(
      () => {
        if (list[index + 1]) select(list[index + 1].id);
        else play(false);
      },
      Math.min(12000, 3200 + scene.text.length * 25) / speed,
    );
    return () => clearTimeout(timer);
  }, [playing, scene?.id, speed, list.length, index]);
  useEffect(() => {
    if (!focus) return;
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") {
        zoom(false);
        play(false);
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [focus]);
  const author = (m: Message) =>
    m.actor === "owner"
      ? "Project owner"
      : room.members.find((v) => v.id === m.actor)?.name || "Former member";
  return (
    <section
      className={"wide replay" + (focus ? " replay-focus" : "")}
      ref={panel}
      aria-label="Shared Evidence Replay"
    >
      <header>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => {
            toggle(!open);
            play(false);
            zoom(false);
          }}
        >
          <span className="replay-signal" aria-hidden="true">
            <i />
            <i />
            <i />
            <i />
            <i />
          </span>
          Shared Evidence Replay
        </button>
        <button
          onClick={() => {
            toggle(!open);
            play(false);
            zoom(false);
          }}
        >
          {open ? "Collapse" : events.length + " events · Open replay"}
        </button>
      </header>
      {open && (
        <>
          <div className="replay-grid">
            <div className="replay-film">
              <div className="replay-scene">
                <Ribbon position={index / Math.max(1, list.length - 1)} />
                {scene ? (
                  <article key={scene.id}>
                    <div className="replay-kicker" aria-live="polite">
                      {String(index + 1).padStart(2, "0")} / {list.length}　 ·　
                      {scene.kind === "recap"
                        ? "AI recap · owner shared"
                        : scene.kind}
                    </div>
                    <h3>{scene.title || scene.text}</h3>
                    {scene.title && <p>{scene.text}</p>}
                    <div className="replay-by">
                      {author(scene)} ·{" "}
                      {new Date(scene.created * 1000).toLocaleString()}
                      {scene.due && " · Due " + scene.due}
                    </div>
                    {scene.suggestion && (
                      <p>Suggested follow-up · {scene.suggestion}</p>
                    )}
                    {scene.documents.map((id) => {
                      const paper = room.papers.find((p) => p.id === id);
                      return (
                        paper && (
                          <div key={id} className="replay-source">
                            {paper.url?.startsWith("https://") ? (
                              <a
                                href={paper.url}
                                target="_blank"
                                rel="noreferrer"
                              >
                                {paper.title} ↗
                              </a>
                            ) : (
                              paper.title
                            )}
                            {scene.passages
                              ?.filter((p) => p.paper === id)
                              .map((p, i) => (
                                <blockquote key={i}>
                                  {p.page ? "p. " + p.page : "Abstract"} ·{" "}
                                  {p.quote}
                                </blockquote>
                              ))}
                          </div>
                        )
                      );
                    })}
                    {prior && (
                      <button
                        className="replay-source"
                        onClick={() => jump(prior.id)}
                      >
                        ↖ {prior.kind} · {prior.text.slice(0, 130)}
                      </button>
                    )}
                    {previousRevision && (
                      <details>
                        <summary>Compare with previous revision</summary>
                        <p>{previousRevision.text}</p>
                      </details>
                    )}
                    {scene.citations?.map((w, i) => (
                      <button
                        key={i}
                        className="replay-source"
                        onClick={() => jump(w.evidence_id)}
                      >
                        ↖ “{w.quote}”
                      </button>
                    ))}
                  </article>
                ) : (
                  <article>
                    <div className="replay-kicker" aria-live="polite">
                      ROOM HISTORY
                    </div>
                    <h3>
                      {events.length
                        ? "No events in this view"
                        : "Start with a question."}
                    </h3>
                    <p>
                      {events.length
                        ? "Choose another filter."
                        : "Post a hypothesis or share a collection to start a replay. Sealed reviews appear only after resolution."}
                    </p>
                  </article>
                )}
              </div>
              <div className="replay-controls">
                <input
                  type="range"
                  aria-label="Replay position"
                  min={0}
                  max={Math.max(1, list.length - 1)}
                  value={index}
                  disabled={list.length < 2}
                  onChange={(e) => {
                    play(false);
                    select(list[+e.target.value].id);
                  }}
                />
                <button
                  aria-label="Previous event"
                  disabled={!index}
                  onClick={() => {
                    play(false);
                    select(list[index - 1].id);
                  }}
                >
                  <SkipBack size={17} />
                </button>
                <button
                  className="replay-play"
                  aria-label={playing ? "Pause replay" : "Play replay"}
                  disabled={list.length < 2}
                  onClick={() => {
                    if (!playing && index === list.length - 1)
                      select(list[0].id);
                    play(!playing);
                  }}
                >
                  {playing ? <Pause size={18} /> : <Play size={18} />}
                </button>
                <button
                  aria-label="Next event"
                  disabled={index >= list.length - 1}
                  onClick={() => {
                    play(false);
                    select(list[index + 1].id);
                  }}
                >
                  <SkipForward size={17} />
                </button>
                <select
                  aria-label="Playback speed"
                  value={speed}
                  onChange={(e) => rate(+e.target.value)}
                >
                  {[0.5, 1, 1.5, 2].map((v) => (
                    <option key={v} value={v}>
                      {v}×
                    </option>
                  ))}
                </select>
                <button
                  aria-label={focus ? "Exit focus" : "Focus replay"}
                  onClick={() => zoom(!focus)}
                >
                  {focus ? <Minimize2 size={17} /> : <Maximize2 size={17} />}
                </button>
              </div>
            </div>
            <aside>
              <select
                aria-label="Filter replay"
                value={filter}
                onChange={(e) => {
                  choose(e.target.value);
                  select("");
                  play(false);
                }}
              >
                <option value="All">All events · {events.length}</option>
                {Object.keys(groups).map((g) => (
                  <option key={g}>{g}</option>
                ))}
              </select>
              <div ref={chapters} className="replay-chapters">
                {list.map((m, i) => (
                  <button
                    key={m.id}
                    aria-current={scene.id === m.id ? "step" : undefined}
                    onClick={() => {
                      play(false);
                      select(m.id);
                    }}
                  >
                    <span>
                      {String(i + 1).padStart(2, "0")}　{m.kind}
                    </span>
                    <strong>{m.title || m.text}</strong>
                  </button>
                ))}
              </div>
            </aside>
          </div>
          {pid && !focus && (
            <Producer
              pid={pid}
              count={events.filter((e) => e.kind !== "recap").length}
              room={room}
              refresh={refresh}
              jump={(id) => {
                jump(id);
                requestAnimationFrame(() =>
                  panel.current?.scrollIntoView({
                    block: "center",
                    behavior: matchMedia("(prefers-reduced-motion: reduce)")
                      .matches
                      ? "instant"
                      : "smooth",
                  }),
                );
              }}
            />
          )}
        </>
      )}
    </section>
  );
}

function Producer({
  pid,
  room,
  refresh,
  jump,
  count,
}: {
  pid: string;
  room: RoomData;
  refresh: Props["refresh"];
  jump: (id: string) => void;
  count: number;
}) {
  const client = useQueryClient();
  const root = "/projects/" + pid;
  const [expanded, expand] = useState(false),
    [busy, setBusy] = useState(""),
    [error, fail] = useState(""),
    [id, select] = useState("");
  const query = useQuery({
    queryKey: ["studio", pid],
    queryFn: () => api<Artifact[]>(root + "/studio"),
    enabled: expanded,
  });
  const turns = query.data?.filter((r) => r.kind === "session_turn") || [];
  const options = turns.filter(
    (r) =>
      ["firewall", "deck"].includes(text(r.body.task)) &&
      r.body.status === "supported" &&
      objects(r.body.refs).length,
  );
  const result = options.find((r) => r.id === id);
  const draft = turns.find((r) => r.body.task === "replay");
  const sources = objects(result?.body.refs);
  const shared = sources.every((s) =>
    room.papers.some((p) => p.id === s.paper),
  );
  const published = room.messages.some(
    (m) => m.kind === "recap" && m.origin === draft?.id,
  );
  async function run(kind: string) {
    fail("");
    setBusy(kind);
    try {
      if (kind === "draft") {
        await post(root + "/studio/turn", {
          task: "replay",
          prompt: "Trace the shared decisions.",
        });
        await client.invalidateQueries({ queryKey: ["studio", pid] });
      } else {
        const response = await post<RoomData>(root + "/room", {
          kind,
          target: kind === "finding" ? result?.id : draft?.id,
          text: "Share approved event",
        });
        await refresh();
        jump(response.messages.at(-1)!.id);
        select("");
        expand(false);
      }
    } catch (e) {
      fail(errorMessage(e));
    } finally {
      setBusy("");
    }
  }
  return (
    <div className="replay-producer">
      <button aria-expanded={expanded} onClick={() => expand(!expanded)}>
        {expanded
          ? "− Close publishing tools"
          : "+ Share evidence or create an AI recap"}
      </button>
      {expanded && (
        <>
          <div className="replay-tools">
            <div>
              <h3>Share a finding</h3>
              <p>
                Publish the statement and quoted passages to everyone in the
                room.
              </p>
              <select
                aria-label="Verified finding"
                value={id}
                onChange={(e) => select(e.target.value)}
              >
                <option value="">Choose a supported statement</option>
                {options.map((o) => (
                  <option key={o.id} value={o.id}>
                    {text(o.body.answer).slice(0, 100)}
                  </option>
                ))}
              </select>
              {!options.length && (
                <p>Check a sentence in Claim Firewall first.</p>
              )}
              {result && (
                <>
                  <p>{text(result.body.answer)}</p>
                  {sources.map((s, i) => (
                    <blockquote key={i}>
                      {text(s.title)} · {text(s.quote)}
                    </blockquote>
                  ))}
                  {!shared && (
                    <p>Add every cited paper to Shared Collections first.</p>
                  )}
                  <button
                    className="button primary"
                    disabled={!shared || !!busy}
                    onClick={() => run("finding")}
                  >
                    Share finding with room
                  </button>
                </>
              )}
            </div>
            <div>
              <h3>Draft a recap</h3>
              <p>
                Send up to 24 recent shared events to NVIDIA for a summary and a
                second review. Sealed reviews stay private. Requires two events.
              </p>
              <button
                className="button"
                disabled={!!busy || count < 2}
                onClick={() => run("draft")}
              >
                {busy === "draft"
                  ? "Tracing events and auditing quotes…"
                  : "Generate private recap"}
              </button>
              {draft && (
                <>
                  <h4>{text(draft.body.title)}</h4>
                  <p>{text(draft.body.answer)}</p>
                  <p>{text(draft.body.next_step)}</p>
                  {objects(draft.body.citations).map((w, i) => (
                    <blockquote key={i}>{text(w.quote)}</blockquote>
                  ))}
                  <p>Private audit · {text(draft.body.audit)}</p>
                  {draft.body.status === "reviewed" && (
                    <button
                      className="button primary"
                      disabled={!!busy || published}
                      onClick={() => run("recap")}
                    >
                      {published ? "Recap shared" : "Approve and share recap"}
                    </button>
                  )}
                </>
              )}
            </div>
          </div>
          {(error || query.isError) && (
            <Note>{error || "Could not load private findings."}</Note>
          )}
        </>
      )}
    </div>
  );
}
