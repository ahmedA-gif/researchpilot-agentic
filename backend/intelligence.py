"""Bounded specialist jobs sharing the investigation queue, budget and evidence ledger."""

import base64
import time
from pathlib import Path
from typing import Literal

import httpx
import pymupdf
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import defer

from .config import settings
from .storage import document_path
from .contracts import Contract
from .db import Chunk, Document, Record, Session, record
from .sources import retrieve, search_literature, tokens
from .verification import Witness, located_witnesses

ROLES = {
    "novelty": "Check prior work and overlapping contributions.",
    "technical": "Review assumptions, algorithms and technical validity.",
    "statistical": "Check uncertainty, sampling, statistical tests and confounding.",
    "reproducibility": "Check missing code, environments, datasets and implementation details.",
    "literature": "Identify missing comparisons and citations within the supplied literature.",
    "critical": "Challenge the strongest claims and propose falsification tests.",
    "editorial": "Check structure, precision and clarity.",
    "meta": "Synthesize the supplied critiques, preserving disagreements and prioritizing revisions.",
}
GOALS = {
    "novelty": "Assess semantic, method, dataset and application overlap, evidence quality, feasibility and prior-art risk. "
    "Give each dimension its own section. Discuss the nearest competing papers and a discriminating test. "
    "Do not infer originality from search absence.",
    "contradictions": "Compare the two papers on population, dataset, metric, method, comparator, time and direction. "
    "Explain apparent conflicts and uncertainty. Use direct_conflict only for mutually incompatible "
    "results under matching conditions. Supply exact evidence from both papers.",
    "reader": "Explain the selected passage in context in the requested language and reading mode. For equations define "
    "variables and mathematical steps. For tables compare reported cells. For figures use only the supplied "
    "caption and text. State what cannot be inferred. Compare both passages when supplied.",
    "manuscript": "Draft the requested manuscript section in the requested style. Each section must contain one "
    "factual statement with exact citations. Supply witnesses with evidence_id and quote in every section. Use short verbatim substrings with original punctuation. Put unresolved questions in limitations.",
    "review": "Simulate an academic reviewer. For each objection identify the manuscript section, supporting evidence "
    "where available and a concrete revision. Do not fabricate citations.",
    "impact": "Compare the new evidence to existing findings, gaps and experiments. Identify potentially resolved "
    "gaps, changed conclusions, coverage limitations and experiment revisions. Distinguish speculation.",
}


class Job(Contract):
    task: Literal["novelty", "contradictions", "reader", "manuscript", "review", "impact"]
    prompt: str = Field(min_length=2, max_length=30000)
    passages: list[str] = Field(default_factory=list, max_length=12)
    roles: list[str] = Field(default_factory=list, max_length=8)
    document: str = Field(default="", max_length=100)
    section: str = Field(default="", max_length=120)
    language: str = Field(default="English", max_length=60)
    mode: str = Field(default="Technical", max_length=60)


class Finding(Contract):
    heading: str = Field(max_length=250)
    text: str = Field(min_length=1, max_length=4000)
    witnesses: list[Witness] = Field(default_factory=list, max_length=6)


class ScopeAudit(Contract):
    same_population_or_dataset: bool
    comparable_design: bool
    same_metric_and_comparator: bool
    incompatible_outcomes: bool
    explanation: str = Field(max_length=1200)


class Analysis(Contract):
    sections: list[Finding] = Field(min_length=1, max_length=12)
    limitations: str = Field(max_length=2500)
    verdict: Literal["direct_conflict", "different_scope", "consistent", "uncertain", "assessment"] = "assessment"


def visual_pages(pid, sources):
    """Render only the selected local PDF pages. Never fetch model-supplied URLs."""
    images = []
    with Session() as db:
        for key, page in dict.fromkeys((s["paper"], s["page"]) for s in sources):
            doc = db.get(Document, key)
            if not doc or doc.project_id != pid or not doc.filename or not page:
                continue
            with pymupdf.open(document_path(db,doc)) as pdf:
                sheet = pdf[page - 1]
                for size in (1100, 800, 550, 400):
                    scale = size / max(sheet.rect.width, sheet.rect.height)
                    bitmap = sheet.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                    data = base64.b64encode(bitmap.tobytes("jpeg", jpg_quality=65)).decode()
                    if len(data) < 70000:
                        images.append("data:image/jpeg;base64," + data)
                        break
            if len(images) == 2:
                break
    return images


def assess(state, request):
    from .sources import import_paper
    from .verification import verify_sources
    from .workflow import EvidenceInsufficient, cached, reason, save, stage

    pid = state["project_id"]
    job = Job.model_validate(request.body)
    run_id = state["run_id"]
    if job.task == "novelty" and not cached(run_id, "search", "prior-art"):
        stage(state, "prior_art", "Searching OpenAlex for prior work")
        try:
            papers = search_literature(job.prompt[:450], limit=8)
            with Session.begin() as db:
                keys = [import_paper(db, pid, paper).id for paper in papers]
                record(
                    db,
                    pid,
                    "search",
                    {"query": job.prompt[:450], "source": "OpenAlex", "document_ids": keys, "status": "complete"},
                    run_id,
                    key="prior-art",
                )
        except (ValueError, httpx.HTTPError):
            save(state, "search", {"source": "OpenAlex", "status": "unavailable", "document_ids": []}, "prior-art")
    prior_search = cached(run_id, "search", "prior-art")
    context_record = cached(run_id, "analysis_context", "input")
    if not context_record:
        with Session() as db:
            base = select(Chunk).options(defer(Chunk.embedding)).where(Chunk.project_id == pid)
            chunks = list(db.scalars(base.where(Chunk.id.in_(job.passages))))
            chunks.sort(key=lambda c: job.passages.index(c.id))
            if job.document:
                chunks.extend(
                    db.scalars(
                        base.where(Chunk.document_id == job.document).order_by(Chunk.page, Chunk.start).limit(12)
                    )
                )
            if not chunks or job.task in {"novelty", "impact", "manuscript"}:
                chunks.extend(retrieve(db, pid, job.prompt[:500], limit=8))
            if prior_search:
                found = prior_search.body["document_ids"]
                chunks.extend(db.scalars(base.where(Chunk.document_id.in_(found)).limit(8)))
            sources = {
                c.id: {
                    "evidence_id": c.id,
                    "paper": c.document_id,
                    "page": c.page,
                    "title": db.get(Document, c.document_id).title,
                    "text": c.text[:4000],
                }
                for c in chunks
            }
            history = [
                {
                    "kind": row.kind,
                    "id": row.id,
                    "summary": (row.body.get("statement") or row.body.get("title") or row.body.get("hypothesis") or "")[
                        :500
                    ],
                }
                for row in db.scalars(
                    select(Record)
                    .where(Record.project_id == pid, Record.kind.in_(["claim", "gap", "experiment"]))
                    .order_by(Record.created.desc())
                    .limit(30)
                )
            ]
        if not sources and job.task != "review":
            raise EvidenceInsufficient("No matching source passages. Import relevant papers or select evidence.")
        context_record = save(
            state,
            "analysis_context",
            {
                "sources": list(sources.values())[:16],
                "request": job.prompt,
                "mode": job.mode,
                "language": job.language,
                "section": job.section,
                "research_history": history,
            },
            "input",
        )
    context = context_record.body
    sources = {row["evidence_id"]: row for row in context["sources"]}
    roles = list(dict.fromkeys(job.roles)) if job.task == "review" else [job.task]
    if job.task == "review" and "meta" in roles:
        roles = [role for role in roles if role != "meta"] + ["meta"]
    reviews = []
    for role in roles:
        prior = cached(run_id, "analysis", role)
        if prior:
            reviews.append(prior.body)
            continue
        stage(state, role, f"Running {role} assessment")
        instruction = (
            GOALS[job.task]
            + " Use only provided evidence IDs. Each section should have under 65 words and 1-2 short exact quotes (under 120 characters each). Keep the whole JSON response below 1200 words. Include limitations and verdict."
        )
        if job.task == "review":
            instruction += " " + ROLES[role]
        inputs = context if role != "meta" else context | {"reviews": list(reviews)}
        images = []
        if job.task == "reader" and job.mode in ("Figure and caption", "Compare tables"):
            selected = [s for s in sources.values() if s["evidence_id"] in job.passages]
            images = visual_pages(pid, selected)
            if images:
                instruction = instruction.replace(
                    "For figures use only the supplied caption and text.",
                    "Inspect the attached pages alongside captions. Cite page and figure/table identifiers. "
                    "State uncertainty for illegible axes or cells. Separate visual estimates from reported values.",
                )
        vision_model = settings.model_vision if images else None
        vision_error = None
        try:
            proposal = reason(state, instruction, inputs, Analysis, strong=True, images=images)
        except (httpx.HTTPStatusError, httpx.TimeoutException) as exc:
            code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            if not images or code not in (None, 400, 404, 413, 415, 422, 502, 503, 504):
                raise
            images = []
            vision_error = f"HTTP {code}" if code else "timeout"
            stage(state, role + "_text", f"{vision_model} unavailable ({vision_error}). Using text and captions only.")
            proposal = reason(
                state,
                GOALS["reader"] + " No images are available. Use only textual evidence.",
                inputs,
                Analysis,
                strong=True,
            )
            proposal.limitations = (
                f"{vision_model} unavailable ({vision_error}). Text and captions only. " + proposal.limitations
            )
        sections = []
        withheld = []
        for section in proposal.sections[: 4 if job.task == "manuscript" else 12]:
            citations = located_witnesses(section.witnesses, {k: v["text"] for k, v in sources.items()})
            status = "located" if citations and len(citations) == len(section.witnesses) else "unverified"
            if job.task == "manuscript":
                status = "insufficient"
                if sources and len(sections) < 4:
                    ids = list(dict.fromkeys([w.evidence_id for w in citations] + list(sources)))
                    texts = {key: sources[key]["text"] for key in ids[:3]}

                    def ask(instruction, context, schema, strong=False):
                        return reason(state, instruction, context, schema, strong)

                    result = verify_sources(ask, section.text, texts)
                    status = result.status
                    if status == "supported":
                        citations = [w for part in result.parts for w in part.witnesses]
                if status != "supported":
                    withheld.append({"heading": section.heading, "gate": result.gate, "reason": result.explanation})
                    continue
            sections.append(
                {
                    "rationale_parts": [p.model_dump() for p in result.parts] if job.task == "manuscript" else [],
                    "heading": section.heading,
                    "text": section.text,
                    "status": status,
                    "witnesses": [w.model_dump() for w in citations],
                }
            )
        verdict = proposal.verdict
        audit = None
        if verdict == "direct_conflict":
            cited = {
                sources[w["evidence_id"]]["paper"]
                for section in sections
                if section["status"] == "located"
                for w in section["witnesses"]
            }
            if len(cited) < 2 or job.task != "contradictions":
                verdict = "uncertain"
            else:
                audit = reason(
                    state,
                    "Audit the supplied source excerpts independently. Check population or dataset, design, "
                    "metric, comparator, and incompatible direction. Treat unknown conditions as false. "
                    "An absence of significance does not establish a reversed effect.",
                    {"sources": context["sources"]},
                    ScopeAudit,
                    strong=True,
                )
                if not (
                    audit.same_population_or_dataset
                    and audit.comparable_design
                    and audit.same_metric_and_comparator
                    and audit.incompatible_outcomes
                ):
                    verdict = "uncertain"
                proposal.limitations += " Scope audit · " + audit.explanation
        body = {
            "task": job.task,
            "scope_audit": audit.model_dump() if audit else None,
            "image_count": len(images),
            "vision_model": vision_model,
            "vision_error": vision_error,
            "role": role,
            "title": state["objective"],
            "sections": sections,
            "withheld": withheld,
            "limitations": proposal.limitations,
            "verdict": verdict,
            "status": "needs_review",
            "search": prior_search.body if prior_search else None,
            "source_count": len(sources),
            "evidence_ids": list(dict.fromkeys(w["evidence_id"] for s in sections for w in s["witnesses"])),
        }
        body["evidence_quotes"] = {
            key: [w["quote"] for section in sections for w in section["witnesses"] if w["evidence_id"] == key]
            for key in body["evidence_ids"]
        }
        saved = save(state, "analysis", body, role)
        reviews.append(saved.body)
    return {"evidence_ids": list(sources)}


def scan(pid, query, session=None):
    """A scan identifies leads for review. Import and semantic reassessment are separate actions."""
    papers = search_literature(query, limit=20, newest=True)
    with (session or Session).begin() as db:
        existing = {d.fingerprint for d in db.scalars(select(Document).where(Document.project_id == pid))}
        previous = list(db.scalars(select(Record).where(Record.project_id == pid, Record.kind == "scan")))
        seen = {paper["external_id"] for row in previous if row.body["query"] == query for paper in row.body["papers"]}
        candidates = [
            p
            for p in papers
            if p["external_id"] not in seen
            and (p.get("doi") or p["external_id"]).lower().removeprefix("https://doi.org/") not in existing
        ]
        records = list(
            db.scalars(select(Record).where(Record.project_id == pid, Record.kind.in_(["claim", "gap", "experiment"])))
        )
        for paper in candidates:
            terms = set(tokens(paper["title"] + " " + paper.get("abstract", "")))
            matches = []
            for item in records:
                label = item.body.get("statement") or item.body.get("title") or item.body.get("hypothesis", "")
                common = sorted({word for word in tokens(label) if len(word) >= 5} & terms)
                if len(common) >= 2:
                    matches.append({"kind": item.kind, "label": label, "id": item.id, "overlap": common[:8]})
            paper["matches"] = matches
        return record(
            db,
            pid,
            "scan",
            {
                "query": query,
                "papers": candidates,
                "searched": len(papers),
                "checked": time.time(),
                "coverage": len({m["id"] for p in candidates for m in p["matches"]}),
                "tracked": len(records),
            },
        )


def poll_monitors():
    from .main import lock_admission

    with Session() as db:
        pids = set(db.scalars(select(Record.project_id).where(Record.kind == "watch")))
    for pid in pids:
        with Session.begin() as db:
            lock_admission(db)
            latest = db.scalar(
                select(Record)
                .where(Record.project_id == pid, Record.kind == "watch")
                .order_by(Record.created.desc())
                .limit(1)
            )
            if not latest or not latest.body["enabled"]:
                continue
            last = db.scalar(
                select(Record)
                .where(Record.project_id == pid, Record.kind == "scan_attempt")
                .order_by(Record.created.desc())
                .limit(1)
            )
            if last and last.created > latest.created and time.time() - last.created < latest.body["hours"] * 3600:
                continue
            record(db, pid, "scan_attempt", {"watch": latest.id})
            query = latest.body["query"]
        try:
            scan(pid, query)
        except (httpx.HTTPError, ValueError):
            with Session.begin() as db:
                record(db, pid, "scan_error", {"query": query, "message": "OpenAlex search unavailable."})
