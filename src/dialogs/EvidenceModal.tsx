import type { LocationMatch } from "../SearchHits";
import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ShieldCheck } from "lucide-react";
import { api } from "../api";
import type { Artifact, Evidence } from "../types";
import { text, strings, objects } from "../types";
import { errorMessage } from "../utils";
import { ExternalLink, Loading, Modal, Note, Status } from "../ui";
import { useWorkspace } from "../workspace";

function locateQuote(passage: string, quote: string) {
  if (!quote.trim()) return null;
  // PDF extraction can insert a newline between words. Preserve the original
  // source characters and tolerate only equivalent runs of whitespace.
  const escaped = quote
    .trim()
    .split(/\s+/)
    .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const match = new RegExp(escaped.join("\\s+"), "u").exec(passage);
  return match
    ? { start: match.index, end: match.index + match[0].length }
    : null;
}

function SourcePassage({
  passage,
  quote,
  start,
}: {
  passage: string;
  quote: string;
  start: number;
}) {
  const [view, setView] = useState<"context" | "quote">("context");
  const [replay, setReplay] = useState(0);
  const [copyStatus, setCopyStatus] = useState("");
  const match = locateQuote(passage, quote);
  if (!match)
    return (
      <>
        <blockquote className="preserve-passage">{passage}</blockquote>
        {quote && (
          <p className="subtle">
            The recorded quotation could not be located in this passage.
          </p>
        )}
      </>
    );
  const excerpt = passage.slice(match.start, match.end);
  const from = start + Array.from(passage.slice(0, match.start)).length;
  const to = from + Array.from(excerpt).length;
  async function copyQuote() {
    try {
      await navigator.clipboard.writeText(excerpt);
      setCopyStatus("Quotation copied.");
    } catch {
      setCopyStatus(
        "Clipboard unavailable. Select the highlighted text to copy it.",
      );
    }
  }
  return (
    <>
      <div className="quote-tools">
        <button
          className="button small"
          aria-pressed={view === "context"}
          onClick={() => setView("context")}
        >
          Full passage
        </button>
        <button
          className="button small"
          aria-pressed={view === "quote"}
          onClick={() => setView("quote")}
        >
          Quote only
        </button>
        <button className="text-link" onClick={() => setReplay(replay + 1)}>
          Replay highlight
        </button>
        <button className="text-link" onClick={copyQuote}>
          Copy quote
        </button>
      </div>
      <p className="quote-location">
        Exact quotation · character offsets {from}–{to}
      </p>
      <blockquote className="preserve-passage">
        {view === "context" && passage.slice(0, match.start)}
        <mark key={replay} className="source-quote">
          {excerpt}
        </mark>
        {view === "context" && passage.slice(match.end)}
      </blockquote>
      {copyStatus && <p role="status">{copyStatus}</p>}
    </>
  );
}

type PagePreview = {
  page: number;
  image: string;
  source: "pdf_text" | "ocr" | null;
  boxes: { left: number; top: number; width: number; height: number }[];
};

export function PDFPage({
  projectId,
  evidenceId,
  claimId,
  quoteIndex,
  location,
}: {
  location?: LocationMatch;
  projectId: string;
  evidenceId: string;
  claimId?: string;
  quoteIndex: number;
}) {
  const [open, setOpen] = useState(!!location);
  const firstLine = useRef<HTMLSpanElement>(null);
  const focusLine = () =>
    firstLine.current?.scrollIntoView({
      block: "center",
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "instant"
        : "smooth",
    });
  const params = location
    ? "?start=" + location.start + "&end=" + location.end
    : claimId
      ? "?claim_id=" +
        encodeURIComponent(claimId) +
        "&quote_index=" +
        quoteIndex
      : "";
  const [replay, setReplay] = useState(0);
  const [showMarks, setShowMarks] = useState(true);
  const preview = useQuery({
    queryKey: ["pdf-page", projectId, evidenceId, params],
    queryFn: () =>
      api<PagePreview>(
        `/projects/${projectId}/evidence/${evidenceId}/preview${params}`,
      ),
    enabled: open,
  });
  return (
    <details
      open={open}
      className="evidence-page-preview"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>Preview PDF page</summary>
      {open &&
        (preview.isPending ? (
          <Loading label="Rendering source page…" />
        ) : preview.isError ? (
          <Note>{errorMessage(preview.error)}</Note>
        ) : (
          <>
            {!!preview.data.boxes.length && (
              <div className="quote-tools">
                <label>
                  <input
                    type="checkbox"
                    checked={showMarks}
                    onChange={(event) => setShowMarks(event.target.checked)}
                  />{" "}
                  Show line highlights
                </label>
                <button
                  className="text-link"
                  disabled={!showMarks}
                  onClick={() => {
                    setReplay(replay + 1);
                    requestAnimationFrame(focusLine);
                  }}
                >
                  Replay page highlight
                </button>
              </div>
            )}
            {showMarks && preview.data.source === "ocr" && (
              <p className="quote-location">
                Scan highlight · positioned using OCR. Check the original image
                if the text looks uncertain.
              </p>
            )}
            {!preview.data.boxes.length && (
              <p className="subtle">
                A unique highlight location was unavailable on this page.
              </p>
            )}
            <figure className="evidence-page-image">
              <img
                onLoad={() => {
                  if (location) requestAnimationFrame(focusLine);
                }}
                src={preview.data.image}
                alt={`Source PDF, page ${preview.data.page}`}
              />
              {showMarks &&
                preview.data.boxes.map((box, index) => (
                  <span
                    aria-hidden="true"
                    className="page-quote-outline"
                    ref={index === 0 ? firstLine : null}
                    key={`${replay}:${index}`}
                    style={{
                      animationDelay: Math.min(500, index * 70) + "ms",
                      left: `${box.left * 100}%`,
                      top: `${box.top * 100}%`,
                      width: `${box.width * 100}%`,
                      height: `${box.height * 100}%`,
                    }}
                  />
                ))}
            </figure>
          </>
        ))}
    </details>
  );
}

export function EvidenceModal({
  claim,
  onClose,
}: {
  claim: Artifact;
  onClose: () => void;
}) {
  const { projectId } = useWorkspace();
  const isSearch = claim.kind === "search";
  const location = claim.body.location as LocationMatch | undefined;
  const ids = strings(claim.body.evidence_ids);
  const [index, setIndex] = useState(0);
  const [quoteIndex, setQuoteIndex] = useState(0);
  const id = ids[index];
  const bySource = claim.body.evidence_quotes as
    | Record<string, unknown>
    | undefined;
  const quotes = bySource ? strings(bySource[id]) : [text(claim.body.quote)];
  const quote = claim.body.demo === true ? "" : quotes[quoteIndex] || "";
  const parts = objects(claim.body.rationale_parts);
  const query = useQuery({
    queryKey: ["evidence", projectId, id],
    queryFn: () => api<Evidence>(`/projects/${projectId}/evidence/${id}`),
    enabled: !!id,
  });
  return (
    <Modal
      title={
        isSearch
          ? text(claim.body.source_title, "Paper match")
          : "A claim, and its source"
      }
      onClose={onClose}
      wide
    >
      <div className="evidence-detail">
        <div className="evidence-claim">
          <span className="eyebrow">
            {isSearch ? "YOUR SEARCH" : "RESEARCH CLAIM"}
          </span>
          <h2>{text(claim.body.statement)}</h2>
          <Status value={text(claim.body.status, "candidate")} />
        </div>
        {claim.body.demo === true && (
          <Note>
            This is illustrative example content. It is not a verified quotation
            from the paper.
          </Note>
        )}
        {ids.length > 1 && (
          <div className="tabs">
            {ids.map((_, i) => (
              <button
                key={i}
                className={i === index ? "active" : ""}
                onClick={() => {
                  setIndex(i);
                  setQuoteIndex(0);
                }}
              >
                Source {i + 1}
              </button>
            ))}
          </div>
        )}
        {parts.length > 0 && (
          <details className="evidence-page-preview">
            <summary>
              Rationale coverage (
              {parts.filter((part) => part.status === "supported").length}/
              {parts.length} supported)
            </summary>
            <ul>
              {parts.map((part, i) => (
                <li key={i}>
                  <Status value={text(part.status)} /> {text(part.part)}
                </li>
              ))}
            </ul>
          </details>
        )}
        {query.isPending && id ? (
          <Loading label="Following the source…" />
        ) : query.isError ? (
          <Note>{errorMessage(query.error)}</Note>
        ) : query.data ? (
          <div className="source-passage">
            <div className="source-heading">
              <span className="eyebrow">
                {query.data.page
                  ? `PAGE ${query.data.page}`
                  : "ABSTRACT / SOURCE NOTE"}
              </span>
              <span className="mono">
                {query.data.start}–{query.data.end}
              </span>
            </div>
            {quotes.length > 1 && (
              <label className="quote-location">
                Quotation{" "}
                <select
                  value={quoteIndex}
                  onChange={(event) =>
                    setQuoteIndex(Number(event.target.value))
                  }
                >
                  {quotes.map((_, i) => (
                    <option key={i} value={i}>
                      Quote {i + 1}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <SourcePassage
              key={`${id}:${quoteIndex}`}
              passage={query.data.text}
              start={query.data.start}
              quote={quote}
            />
            {query.data.document?.filename && query.data.page > 0 && (
              <PDFPage
                location={location}
                key={query.data.id}
                projectId={projectId}
                evidenceId={query.data.id}
                claimId={
                  (claim.kind === "claim" ||
                    (claim.kind === "analysis" &&
                      Number(claim.body.preview_index) >= 0)) &&
                  quote
                    ? claim.id
                    : undefined
                }
                quoteIndex={
                  claim.kind === "analysis"
                    ? Math.max(0, Number(claim.body.preview_index) || 0)
                    : quoteIndex
                }
              />
            )}
            {query.data.document && (
              <div className="source-reference">
                <h3>{query.data.document.title}</h3>
                <p>{query.data.document.authors?.join(", ")}</p>
                {query.data.document.filename && query.data.page ? (
                  <a
                    className="text-link"
                    target="_blank"
                    rel="noopener noreferrer"
                    href={`/api/v1/projects/${projectId}/documents/${query.data.document.id}/file#page=${query.data.page}`}
                  >
                    Open PDF at page {query.data.page}
                  </a>
                ) : (
                  <ExternalLink href={query.data.document.url}>
                    Open original source
                  </ExternalLink>
                )}
              </div>
            )}
          </div>
        ) : (
          <Note>No source passage is attached to this claim.</Note>
        )}
        {Boolean(claim.body.verification || claim.body.explanation) && (
          <div className="verification-note">
            <ShieldCheck size={18} />
            <div>
              <h3>Verification assessment</h3>
              {claim.body.verification_gate === "incomplete_coverage" && (
                <p>Some parts of this claim lack a matched quote.</p>
              )}
              {claim.body.verification_gate === "audit_rejected" && (
                <p>
                  The independent check did not confirm the proposed verdict.
                </p>
              )}
              {claim.body.verification_gate === "budget_limit" && (
                <p>The run reached its budget before the independent check.</p>
              )}
              <p>
                {text(claim.body.verification, text(claim.body.explanation))}
              </p>
            </div>
          </div>
        )}
        <div className="lineage">
          <span>Source</span>
          <ArrowRight size={13} />
          <span>Passage</span>
          <ArrowRight size={13} />
          <span>Claim</span>
          <ArrowRight size={13} />
          <span>Verification</span>
        </div>
      </div>
    </Modal>
  );
}
