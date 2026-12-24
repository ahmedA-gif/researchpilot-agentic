import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "./api";
import { useWorkspace } from "./workspace";
import { Loading, Note } from "./ui";
type Node = { id: string; kind: string; label: string };
type Edge = { source: string; target: string; relation: string };
type Graph = { nodes: Node[]; edges: Edge[] };
const colors: Record<string, string> = {
  document: "#8de3d1",
  claim: "#f7c27f",
  author: "#bdb8ff",
  gap: "#ff97aa",
};
export function Universe() {
  const { projectId, snapshot, inspectClaim } = useWorkspace();
  const graph = useQuery({
    queryKey: [
      "universe",
      projectId,
      snapshot.documents.length,
      snapshot.claims.length,
      snapshot.gaps.length,
    ],
    queryFn: () => api<Graph>("/projects/" + projectId + "/graph"),
  });
  const [active, pick] = useState("");
  const [q, query] = useState("");
  const [spin, rotate] = useState(
    !matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const [angle, turn] = useState([0, 0.25]);
  const [zoom, scale] = useState(1);
  const drag = useRef<number[] | null>(null);
  const { nodes, edges } = useMemo(() => {
    const nodes = [...(graph.data?.nodes || [])],
      edges = [...(graph.data?.edges || [])];
    const seen = new Set<string>();
    for (const d of snapshot.documents)
      for (const a of d.authors) {
        const key = "author:" + a.toLowerCase().trim();
        if (!seen.has(key)) {
          seen.add(key);
          nodes.push({ id: key, label: a, kind: "author" });
        }
        edges.push({ source: key, target: d.id, relation: "authored" });
      }
    return { nodes, edges };
  }, [graph.data, snapshot.documents]);
  useEffect(() => {
    if (!spin) return;
    const timer = setInterval(() => {
      if (!document.hidden) turn(([a, b]) => [a + 0.004, b]);
    }, 48);
    return () => clearInterval(timer);
  }, [spin]);
  if (graph.isError) return <Note>Graph unavailable. Try again.</Note>;
  if (!graph.data) return <Loading />;
  if (!nodes.length)
    return (
      <Link className="button" to="/library">
        Add papers to start the map
      </Link>
    );
  const focus = nodes.find((n) => n.id === active) || nodes[0];
  const near = edges.filter(
    (e) => e.source === focus.id || e.target === focus.id,
  );
  const nearby = new Set(near.flatMap((e) => [e.source, e.target]));
  const filtered = nodes.filter((n) =>
    n.label.toLowerCase().includes(q.toLowerCase()),
  );
  const pool = [
    ...new Set([focus, ...nodes.filter((n) => nearby.has(n.id)), ...filtered]),
  ].slice(0, 130);
  const [a, b] = angle;
  const points = pool
    .map((n) => {
      const i = nodes.indexOf(n);
      const phi = Math.acos(1 - (2 * (i + 0.5)) / nodes.length),
        theta = i * 2.39996 + a;
      const x = Math.sin(phi) * Math.cos(theta),
        y = Math.cos(phi),
        z = Math.sin(phi) * Math.sin(theta);
      const depth = y * Math.sin(b) + z * Math.cos(b);
      const k = (zoom * 200) / (1.17 - 0.43 * depth);
      return {
        ...n,
        x: 345 + x * k * 1.32,
        y: 235 + (y * Math.cos(b) - z * Math.sin(b)) * k,
        r: 5 + 4 * (depth + 1),
        depth,
      };
    })
    .sort((n, m) => n.depth - m.depth);
  const byId = new Map(points.map((n) => [n.id, n]));
  const choose = (id: string) => {
    rotate(false);
    pick(id);
  };
  const claim = snapshot.claims.find((c) => c.id === focus.id);
  return (
    <div className="spatial">
      <div className="constellation">
        <div className="space-controls">
          <button className="button" onClick={() => rotate(!spin)}>
            {spin ? "Pause rotation" : "Rotate"}
          </button>
          <label>
            Zoom
            <input
              type="range"
              min=".55"
              max="2"
              step=".05"
              value={zoom}
              onChange={(e) => scale(+e.target.value)}
            />
          </label>
        </div>
        <svg
          viewBox="0 0 690 470"
          aria-label="Three dimensional research network"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key.startsWith("Arrow")) {
              e.preventDefault();
              rotate(false);
              turn([
                a +
                  (e.key === "ArrowLeft"
                    ? -0.12
                    : e.key === "ArrowRight"
                      ? 0.12
                      : 0),
                b +
                  (e.key === "ArrowUp"
                    ? -0.12
                    : e.key === "ArrowDown"
                      ? 0.12
                      : 0),
              ]);
            }
          }}
          onPointerDown={(e) => {
            rotate(false);
            drag.current = [e.clientX, e.clientY, a, b];
            if (e.target === e.currentTarget)
              e.currentTarget.setPointerCapture(e.pointerId);
          }}
          onPointerMove={(e) => {
            if (drag.current && e.buttons) {
              const [x, y, r, t] = drag.current;
              turn([r + (e.clientX - x) / 100, t + (e.clientY - y) / 100]);
            }
          }}
          onPointerUp={() => (drag.current = null)}
          onPointerCancel={() => (drag.current = null)}
        >
          <circle
            cx="345"
            cy="235"
            r="190"
            stroke="#fff2"
            fill="none"
            strokeDasharray="2 7"
          />
          {edges.map((e, i) => {
            const u = byId.get(e.source),
              v = byId.get(e.target);
            return u && v ? (
              <line
                key={i}
                x1={u.x}
                y1={u.y}
                x2={v.x}
                y2={v.y}
                stroke={near.includes(e) ? "#ffc783" : "#97b7d047"}
                strokeWidth={near.includes(e) ? 1.7 : 0.8}
              />
            ) : null;
          })}
          {points.map((n) => (
            <g
              key={n.id}
              transform={`translate(${n.x} ${n.y})`}
              onClick={() => choose(n.id)}
              role="button"
              aria-label={n.label}
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === "Enter") choose(n.id);
              }}
            >
              <title>{n.label}</title>
              <circle r={n.r + 6} fill={colors[n.kind]} opacity=".14" />
              <circle
                r={n.r}
                fill={colors[n.kind]}
                stroke={n.id === focus.id ? "white" : "none"}
                strokeWidth={3}
              />
              {(n.id === focus.id ||
                nearby.has(n.id) ||
                points.length < 10) && (
                <text
                  y={n.r + 17}
                  textAnchor="middle"
                  fill="white"
                  fontSize={12}
                >
                  {n.label.slice(0, 23)}
                </text>
              )}
            </g>
          ))}
        </svg>
        <footer>
          Drag or use arrow keys · {points.length} of {nodes.length} nodes ·
          Authors grouped by name
        </footer>
      </div>
      <section className="sheet">
        <label>
          Find a node
          <input
            type="search"
            value={q}
            onChange={(e) => query(e.target.value)}
          />
        </label>
        <select
          aria-label="Select a node"
          value={focus.id}
          onChange={(e) => choose(e.target.value)}
        >
          {filtered.map((n) => (
            <option key={n.id} value={n.id}>
              {n.kind} · {n.label}
            </option>
          ))}
        </select>
        <h3>{focus.label}</h3>
        {claim && (
          <button
            className="button primary"
            onClick={() => inspectClaim(claim)}
          >
            Inspect evidence
          </button>
        )}
        {focus.kind === "document" && (
          <Link className="button primary" to={"/reader?paper=" + focus.id}>
            Open paper
          </Link>
        )}
        <h4>{near.length} connections</h4>
        {near.map((edge, i) => {
          const node = nodes.find(
            (n) =>
              n.id === (edge.source === focus.id ? edge.target : edge.source),
          );
          return (
            node && (
              <button
                className="turn-history"
                key={i}
                onClick={() => choose(node.id)}
              >
                <small>{edge.relation}</small>
                {node.label}
              </button>
            )
          );
        })}
      </section>
    </div>
  );
}
