import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, post } from "./api";
import type { Paper } from "./types";
import { errorMessage } from "./utils";
import { Replay } from "./Replay";
import { Loading, Note } from "./ui";

type Member = { id: string; name: string; role: string };
export type Message = {
  title?: string;
  origin?: string;
  suggestion?: string;
  citations?: { evidence_id: string; quote: string }[];
  passages?: { paper: string; page: number; quote: string }[];
  id: string;
  actor: string;
  due?: string;
  text: string;
  kind: string;
  target: string;
  assignee: string;
  documents: string[];
  created: number;
};
export type RoomData = {
  project: string;
  actor: string;
  role: string;
  members: Member[];
  messages: Message[];
  papers: Paper[];
};

export function GuestRoom() {
  const [token] = useState(() => location.hash.slice(1));
  return (
    <main className="studio guest">
      <h1>ResearchPilot / Collaboration</h1>
      <Room token={token} path="guest" />
    </main>
  );
}
export function Room({
  pid,
  token,
  path,
  papers = [],
}: {
  pid?: string;
  token?: string;
  path: string;
  papers?: Paper[];
}) {
  const [due, setDue] = useState("");
  const [message, setMessage] = useState("");
  const [target, setTarget] = useState("");
  const [assignee, setAssignee] = useState("");
  const [docs, setDocs] = useState<string[]>([]);
  const [role, setRole] = useState("reviewer");
  const [link, setLink] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [action, setAction] = useState(
    path === "supervisor"
      ? "milestone"
      : path === "collections"
        ? "collection"
        : path === "requests"
          ? "task"
          : "comment",
  );
  const base = "/projects/" + pid;
  function request(payload?: unknown) {
    return pid
      ? payload
        ? post<RoomData>(base + "/room", payload)
        : api<RoomData>(base + "/room")
      : api<RoomData>("/guest-room", {
          method: "POST",
          headers: { Authorization: "Bearer " + token },
          body: JSON.stringify(payload ?? null),
        });
  }
  const query = useQuery({
    queryKey: ["room", pid, path],
    queryFn: () => request(),
    refetchInterval: path === "supervisor" || token ? 5000 : 15000,
    retry: false,
  });
  async function send(kind: string, id = target) {
    setPending(true);
    setError("");
    try {
      if (kind === "invite") {
        const invite = await post<{ token: string }>(base + "/members", {
          name: message,
          role,
        });
        setLink(location.origin + "/room#" + invite.token);
      } else
        await request({
          kind,
          due: kind === "milestone" ? due : "",
          text: kind === "revoke" ? "Access revoked" : message,
          target: id,
          assignee,
          documents: kind === "collection" ? docs : [],
        });
      setMessage("");
      setTarget("");
      setDocs([]);
      await query.refetch();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setPending(false);
    }
  }
  if (query.isError || !query.data)
    return query.isError ? (
      <Note>{errorMessage(query.error)}</Note>
    ) : (
      <Loading />
    );
  const room = query.data;
  const name = (id: string) =>
    id === "owner"
      ? "Owner"
      : room.members.find((m) => m.id === id)?.name || "Former member";
  const tasks = room.messages.filter(
    (m) =>
      m.kind === "task" &&
      (action !== "review" ||
        (m.actor !== room.actor &&
          (!m.assignee || m.assignee === room.actor) &&
          !room.messages.some(
            (x) =>
              x.kind === "review" &&
              x.target === m.id &&
              x.actor === room.actor,
          ))) &&
      !room.messages.some((x) => x.kind === "resolution" && x.target === m.id),
  );
  const options =
    room.role === "owner"
      ? [
          "comment",
          "task",
          "resolution",
          "suggestion",
          "milestone",
          "revision",
          "feedback",
          "complete",
          "hypothesis",
          "decision",
        ]
      : room.role === "supervisor"
        ? [
            "comment",
            "task",
            "review",
            "suggestion",
            "milestone",
            "feedback",
            "complete",
            "hypothesis",
            "decision",
          ]
        : room.role === "editor"
          ? ["comment", "suggestion", "review", "revision", "hypothesis"]
          : ["comment", "review"];
  const milestones = room.messages.filter((m) => m.kind === "milestone");
  const finished = (id: string) =>
    room.messages.some((m) => m.kind === "complete" && m.target === id);
  const pendingSteps = milestones.filter(
    (m) =>
      !finished(m.id) && (room.role !== "editor" || m.assignee === room.actor),
  );
  const done = milestones.filter((m) => finished(m.id)).length;
  return (
    <div className="studio-grid">
      <Replay
        pid={pid}
        room={room}
        refresh={query.refetch}
        expanded={path === "supervisor" || path === "guest"}
      />
      {(milestones.length > 0 || path === "supervisor") && (
        <div className="sheet wide milestones">
          <h2>
            Thesis milestones · {done} of {milestones.length} complete
          </h2>
          <p>
            Messages, feedback and submitted revisions are visible to everyone
            in this project room. Invite a student as an editor or a supervisor
            from Research Team.
          </p>
          <progress value={done} max={milestones.length || 1} />
          {milestones.map((m) => {
            const related = room.messages.filter((e) => e.target === m.id);
            return (
              <details key={m.id}>
                <summary>
                  {finished(m.id)
                    ? "Completed"
                    : related.some((v) => v.kind === "revision")
                      ? "In review"
                      : "Open"}{" "}
                  · {m.text} · {m.due} ·{" "}
                  {m.assignee ? name(m.assignee) : "Owner"}
                </summary>
                {related.map((v) => (
                  <blockquote key={v.id}>
                    {name(v.actor)} · {v.kind} · {v.text}
                  </blockquote>
                ))}
              </details>
            );
          })}
        </div>
      )}
      <section className="sheet">
        <h2>{room.project}</h2>
        <p>
          {room.role} access · {room.members.length} invited members
        </p>
        {path === "team" && (
          <>
            <label>
              Member name
              <input
                maxLength={80}
                value={message}
                onChange={(e) => setMessage(e.target.value)}
              />
            </label>
            <label>
              Access
              <select value={role} onChange={(e) => setRole(e.target.value)}>
                {["reader", "reviewer", "editor", "supervisor"].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
            <button
              className="button primary"
              disabled={!message.trim() || pending}
              onClick={() => send("invite")}
            >
              Create 30-day invitation
            </button>
            {link && (
              <label>
                Private invitation link
                <input
                  readOnly
                  value={link}
                  onFocus={(e) => e.target.select()}
                />
              </label>
            )}
            {room.members.map((m) => (
              <div className="entry" key={m.id}>
                {m.name} · {m.role}{" "}
                <button
                  className="text-link"
                  onClick={() => send("revoke", m.id)}
                >
                  Revoke access
                </button>
              </div>
            ))}
          </>
        )}
        {path === "collections" && (
          <>
            {papers.map((d) => (
              <label className="check" key={d.id}>
                <input
                  type="checkbox"
                  checked={docs.includes(d.id)}
                  onChange={(e) =>
                    setDocs(
                      e.target.checked
                        ? [...docs, d.id]
                        : docs.filter((x) => x !== d.id),
                    )
                  }
                />
                {d.title}
              </label>
            ))}
            <p>Share selected titles and public links with this room.</p>
          </>
        )}
        {path !== "team" && room.role !== "reader" && (
          <>
            {path !== "collections" && (
              <label>
                Activity
                <select
                  value={action}
                  onChange={(e) => {
                    setAction(e.target.value);
                    setTarget("");
                    setAssignee("");
                  }}
                >
                  {options.map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              </label>
            )}
            {["hypothesis", "decision"].includes(action) && (
              <label>
                Builds on
                <select
                  value={target}
                  onChange={(e) => setTarget(e.target.value)}
                >
                  <option value="">New thread</option>
                  {room.messages
                    .filter((m) =>
                      ["hypothesis", "decision", "finding"].includes(m.kind),
                    )
                    .map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.kind} · {m.text.slice(0, 90)}
                      </option>
                    ))}
                </select>
              </label>
            )}
            {action === "milestone" && (
              <>
                <label>
                  Due date
                  <input
                    type="date"
                    value={due}
                    onChange={(e) => setDue(e.target.value)}
                  />
                </label>
                <label>
                  Student
                  <select
                    value={assignee}
                    onChange={(e) => setAssignee(e.target.value)}
                  >
                    <option value="">Project owner</option>
                    {room.members
                      .filter((m) => m.role === "editor")
                      .map((m) => (
                        <option value={m.id} key={m.id}>
                          {m.name}
                        </option>
                      ))}
                  </select>
                </label>
              </>
            )}
            {["revision", "feedback", "complete"].includes(action) && (
              <label>
                Milestone
                <select
                  value={target}
                  onChange={(e) => setTarget(e.target.value)}
                >
                  <option value="">Choose a milestone</option>
                  {pendingSteps.map((m) => (
                    <option value={m.id} key={m.id}>
                      {m.text}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {action === "task" && (
              <label>
                Assign to
                <select
                  value={assignee}
                  onChange={(e) => setAssignee(e.target.value)}
                >
                  <option value="">All reviewers</option>
                  {room.members
                    .filter((m) => m.role !== "reader" && m.id !== room.actor)
                    .map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name}
                      </option>
                    ))}
                </select>
              </label>
            )}
            {["review", "resolution"].includes(action) && (
              <label>
                Open request
                <select
                  value={target}
                  onChange={(e) => setTarget(e.target.value)}
                >
                  <option value="">Select a request</option>
                  {tasks.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.text.slice(0, 80)}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label>
              {action === "collection"
                ? "Collection name"
                : "Message or manuscript excerpt"}
              <textarea
                rows={6}
                value={message}
                onChange={(e) => setMessage(e.target.value)}
              />
            </label>
            <button
              className="button primary"
              disabled={
                !message.trim() ||
                (action === "milestone" && !due) ||
                (["revision", "feedback", "complete"].includes(action) &&
                  !target) ||
                pending ||
                (["review", "resolution"].includes(action) &&
                  !tasks.some((t) => t.id === target))
              }
              onClick={() => send(action)}
            >
              Submit {action}
            </button>
          </>
        )}
        {error && <Note>{error}</Note>}
      </section>
      <section className="sheet">
        <h2>Room activity</h2>
        {!room.messages.length && (
          <p>Shared papers, tasks and reviews will appear here.</p>
        )}
        {[...room.messages].reverse().map((m) => (
          <article className="entry" key={m.id}>
            <small>
              {name(m.actor)} · {m.kind} ·{" "}
              {new Date(m.created * 1000).toLocaleDateString()}
            </small>
            {m.assignee && m.kind === "task" && (
              <p>Assigned to {name(m.assignee)}</p>
            )}
            {m.target && m.kind !== "revoke" && (
              <blockquote>
                {room.messages.find((t) => t.id === m.target)?.text}
              </blockquote>
            )}
            <p>{m.text}</p>
            {m.documents.map((id) => {
              const d = room.papers.find((p) => p.id === id);
              return (
                <p key={id}>
                  {d?.url?.startsWith("https://") ? (
                    <a
                      className="text-link"
                      href={d.url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {d.title}
                    </a>
                  ) : (
                    d?.title
                  )}
                </p>
              );
            })}
          </article>
        ))}
      </section>
    </div>
  );
}
