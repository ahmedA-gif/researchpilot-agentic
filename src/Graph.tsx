import { useNavigate } from "react-router-dom";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Maximize2, Minus, Plus } from "lucide-react";
import { api } from "./api";
import type { Artifact, Paper } from "./types";
import { text } from "./types";

export function EvidenceGraph({
  papers,
  claims,
  projectId,
  compact = false,
  onClaim,
  onExpand,
}: {
  papers: Paper[];
  claims: Artifact[];
  projectId: string;
  compact?: boolean;
  onClaim: (claim: Artifact) => void;
  onExpand?: () => void;
}) {
  const navigate = useNavigate();
  const [zoom, setZoom] = useState(1);
  const [hover, setHover] = useState<string | null>(null);
  const graph = useQuery({
    queryKey: ["graph", projectId, claims.length, papers.length],
    queryFn: () =>
      api<{ edges: { source: string; target: string; relation: string }[] }>(
        `/projects/${projectId}/graph`,
      ),
  });
  const linkedClaim = (paperId: string) => {
    const ids = new Set(
      (graph.data?.edges || []).flatMap((edge) =>
        edge.source === paperId
          ? [edge.target]
          : edge.target === paperId
            ? [edge.source]
            : [],
      ),
    );
    return claims.find((claim) => ids.has(claim.id));
  };
  const nodes = papers.slice(0, 8).map((paper, i, all) => {
    const angle = (i / all.length) * Math.PI * 2 - 0.5;
    return {
      paper,
      x: 300 + Math.cos(angle) * (i % 2 ? 172 : 195),
      y: 178 + Math.sin(angle) * (i % 2 ? 103 : 118),
    };
  });
  return (
    <div className={`graph-canvas ${compact ? "compact" : ""}`}>
      <div className="graph-legend">
        <span>
          <i className="legend-paper" />
          Sources
        </span>
        <span>
          <i className="legend-claim" />
          Claims
        </span>
        <span>
          <i className="legend-root" />
          Research question
        </span>
      </div>
      {papers.length > 0 ? (
        <svg
          viewBox="0 0 600 360"
          role="img"
          aria-label={`Evidence graph with ${papers.length} sources and ${claims.length} claims`}
        >
          <defs>
            <radialGradient id="graphGlow">
              <stop offset="0" stopColor="#b8cfc1" stopOpacity=".45" />
              <stop offset="1" stopColor="#d8e4d7" stopOpacity="0" />
            </radialGradient>
          </defs>
          <circle cx="300" cy="180" r="175" fill="url(#graphGlow)" />
          <g
            transform={`translate(300 180) scale(${zoom}) translate(-300 -180)`}
          >
            <ellipse className="orbit" cx="300" cy="180" rx="195" ry="123" />
            <ellipse className="orbit" cx="300" cy="180" rx="109" ry="71" />
            {nodes.map(({ paper, x, y }, i) => (
              <g key={paper.id}>
                <path
                  d={`M 300 180 Q ${(x + 300) / 2} ${y + 35} ${x} ${y}`}
                  className={`graph-line ${hover === paper.id ? "active" : ""}`}
                />
                {linkedClaim(paper.id) && (
                  <>
                    <line
                      x1={x}
                      y1={y}
                      x2={(x + 300) / 2 + 12}
                      y2={(y + 180) / 2 - 16}
                      className="graph-line secondary"
                    />
                    <circle
                      cx={(x + 300) / 2 + 12}
                      cy={(y + 180) / 2 - 16}
                      r="5"
                      className="claim-dot"
                      onClick={() => onClaim(linkedClaim(paper.id)!)}
                      role="button"
                      tabIndex={0}
                      aria-label={`Inspect source-linked claim ${i + 1}`}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") onClaim(linkedClaim(paper.id)!);
                      }}
                    />
                  </>
                )}
                <g
                  className="source-node"
                  tabIndex={0}
                  role="link"
                  aria-label={`Read ${paper.title}`}
                  onFocus={() => setHover(paper.id)}
                  onBlur={() => setHover(null)}
                  onClick={() =>
                    navigate("/reader?paper=" + encodeURIComponent(paper.id))
                  }
                  onKeyDown={(e) => {
                    if (e.key === "Enter")
                      navigate("/reader?paper=" + encodeURIComponent(paper.id));
                  }}
                  onMouseEnter={() => setHover(paper.id)}
                  onMouseLeave={() => setHover(null)}
                >
                  <circle
                    cx={x}
                    cy={y}
                    r={hover === paper.id ? 17 : 14}
                    className="paper-dot"
                  />
                  <text x={x} y={y + 3.5} className="node-number">
                    {(i + 1).toString().padStart(2, "0")}
                  </text>
                  <text
                    x={x}
                    y={y + 32}
                    className="node-label"
                    textAnchor="middle"
                  >
                    {paper.authors[0]?.split(" ").at(-1) || paper.source} ·{" "}
                    {paper.year}
                  </text>
                  <title>{paper.title}</title>
                </g>
              </g>
            ))}
            <circle
              cx="300"
              cy="180"
              r="35"
              fill="#edf2ec"
              stroke="#b5c7b9"
              strokeWidth="1"
            />
            <circle cx="300" cy="180" r="23" fill="#31564b" />
            <text
              x="300"
              y="184"
              textAnchor="middle"
              fill="#f5f7ed"
              fontSize="11"
              fontFamily="Georgia"
            >
              RQ
            </text>
          </g>
        </svg>
      ) : (
        <div className="graph-empty">
          Your evidence network will grow
          <br />
          as you add sources and investigate.
        </div>
      )}
      <div className="graph-bottom">
        <span>
          {papers.length
            ? hover
              ? papers.find((p) => p.id === hover)?.title
              : "Select a source to read it or a claim to inspect it."
            : "Add a paper to begin."}
        </span>
        <div>
          {!compact && (
            <>
              <button
                aria-label="Zoom out"
                className="icon-button"
                onClick={() => setZoom(Math.max(0.65, zoom - 0.15))}
              >
                <Minus size={15} />
              </button>
              <button
                aria-label="Zoom in"
                className="icon-button"
                onClick={() => setZoom(Math.min(1.6, zoom + 0.15))}
              >
                <Plus size={15} />
              </button>
            </>
          )}
          {onExpand && (
            <button
              className="icon-button"
              aria-label="Expand evidence graph"
              onClick={onExpand}
            >
              <Maximize2 size={15} />
            </button>
          )}
        </div>
      </div>
      {!compact && claims.length > 0 && (
        <div className="graph-claim-list">
          {claims.slice(0, 4).map((claim, i) => (
            <button key={claim.id} onClick={() => onClaim(claim)}>
              <span>{(i + 1).toString().padStart(2, "0")}</span>
              {text(claim.body.statement)}
              <ArrowUpRight size={15} />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
