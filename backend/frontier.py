"""Short, metered research turns. No model can share, approve or execute."""

import re
import time
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import defer

from .accounts import identity, throttle
from .config import settings
from .contracts import Budget, Contract
from .db import Chunk, Document, Record, Run, emit, record
from .models import BudgetExceeded, ModelRouter, ProviderUnavailable
from .sources import retrieve
from .studio import latest, scoped
from .verification import Witness, located_witnesses, verify_sources

router = APIRouter(prefix="/api/v1/projects/{pid}/studio")


class Turn(Contract):
    task: Literal["defense", "firewall", "copilot", "radar", "detective", "twin", "timeline", "deck", "replay"]
    prompt: str = Field(min_length=2, max_length=3000)
    document: str = Field(default="", max_length=100)
    compare: str = Field(default="", max_length=100)
    parent: str = Field(default="", max_length=100)
    role: Literal["methods", "findings", "decisions"] = "methods"
    consent: bool = False
    dataset_query: str = Field(default="", max_length=100)
    language: str = Field(default="English", max_length=40)


class Answer(Contract):
    title: str = Field(min_length=1, max_length=130)
    answer: str = Field(min_length=1, max_length=2000)
    next_step: str = Field(min_length=1, max_length=500)
    witnesses: list[Witness] = Field(default_factory=list, max_length=6)


class Scope(Contract):
    compatible: bool
    opposite: bool
    reason: str = Field(max_length=800)


GOALS = {
    "defense": "You are the thesis examiner for the specified role. Pose one specific oral exam question in next_step. In answer evaluate the student's last reply against the previous question and evidence, or introduce the stakes on the first turn. Give concrete feedback and challenge one assumption.",
    "copilot": "Answer the specific question about this paper in the requested language in at most 75 words. Use conversation history for follow-ups. Ground every factual answer in the supplied passages. If evidence is missing state that. Give one follow-up question.",
    "radar": "Propose one testable underexplored question as title. Compare the prior evidence to the question. State what is unknown, identify a realistic baseline and assess data availability, cost and feasibility. Treat candidate datasets as unconfirmed. Never claim global novelty. Propose a falsification test.",
    "detective": "Audit the paper for reproducibility. Contrast specified and missing data access, sample sizes, splits, baseline, metrics, seeds and implementation. Identify inconsistent methods or quantities with evidence. Distinguish not reported here from actually unavailable. Give an actionable replication check.",
    "twin": "Summarize only explicitly expressed research preferences, expertise and recurring gaps in these notes or reviews. Cite repeated topics by count only when present. Separate stated skills from suggested learning goals. Draft a short editable first-person research profile. No commands. Leave witnesses empty.",
    "timeline": "Explain how the later paper changes or qualifies the earlier finding. Compare scope, controls, metrics and direction. Quote both papers and call out what cannot be compared. No unsupported causal or historical claims.",
    "deck": "Propose one precise, concise factual statement supported by this paper in answer, under 40 words. Title is a neutral topic heading. Supply the exact supporting passage. Put one discussion question in next_step.",
}


def dataset_candidates(term):
    try:
        r = httpx.get("https://huggingface.co/api/datasets", params={"search": term[:100], "limit": 5}, timeout=6)
        r.raise_for_status()
        return [
            {"name": x["id"], "url": "https://huggingface.co/datasets/" + x["id"], "gated": bool(x.get("gated"))}
            for x in r.json()
            if re.fullmatch(r"[\w.-]+/[\w.-]+", x.get("id", ""))
        ], True
    except (httpx.HTTPError, ValueError, AttributeError, TypeError):
        return [], False


PASSAGE = re.compile(r"\[([0-9a-fA-F-]{36}|example-evidence-\d+)\]")
NUMBERED = re.compile(r"\[\d+(?:\s*[-,–]\s*\d+)*\]")


def collect(db, pid, job):
    if job.task == "replay":
        from .replay import sources_for
        from .rooms import snapshot

        return {}, sources_for(snapshot(db, pid))
    if job.task in {"deck", "copilot", "detective", "timeline"} and not job.document:
        raise HTTPException(422, "Choose a paper first.")
    if job.task == "timeline" and (not job.compare or job.compare == job.document):
        raise HTTPException(422, "Choose two different papers.")
    context = {"prompt": job.prompt, "language": job.language, "role": job.role, "history": []}
    prior = job.parent
    for _ in range(4):
        if not prior:
            break
        row = scoped(db, pid, Record, prior)
        if row.kind != "session_turn" or row.body["task"] != job.task or row.body["document"] != job.document:
            raise HTTPException(409, "Start a new conversation for this paper.")
        context["history"].insert(0, {k: row.body.get(k) for k in ("prompt", "answer", "next_step")})
        prior = row.body.get("parent")
    if job.task == "twin":
        if not job.consent:
            raise HTTPException(422, "Consent is required to analyze your learning history.")
        rows = db.scalars(
            select(Record)
            .where(Record.project_id == pid, Record.kind.in_(["annotation", "session_turn", "claim"]))
            .order_by(Record.created.desc())
            .limit(60)
        )
        context["notes"] = [
            (r.body.get("note") or r.body.get("statement") or r.body.get("prompt", ""))[:260]
            for r in rows
            if r.kind == "annotation"
            or r.body.get("status") in ("insufficient", "contradicted")
            or r.body.get("task") == "defense"
        ]
        return context, {}
    sources = {}
    query = job.prompt
    if job.task == "detective":
        query += " dataset random seed test split baseline sample size training evaluation code availability"
    for docid in [job.document] + ([job.compare] if job.task == "timeline" else []):
        if docid:
            scoped(db, pid, Document, docid)
        hits = retrieve(db, pid, query, limit=6, document_id=docid or None)
        base = select(Chunk).options(defer(Chunk.embedding)).where(Chunk.project_id == pid)
        if docid:
            base = base.where(Chunk.document_id == docid)
        if job.task == "firewall":
            if NUMBERED.search(query):
                context["unresolved"] = True
                continue
            cited = PASSAGE.findall(query)
            if cited:
                hits = [scoped(db, pid, Chunk, key) for key in dict.fromkeys(cited)]
                if len(hits) > 3:
                    raise HTTPException(422, "Check up to three citations per sentence.")
                if docid and any(h.document_id != docid for h in hits):
                    raise HTTPException(422, "A citation belongs to another paper.")
        else:
            hits += list(db.scalars(base.order_by(Chunk.page, Chunk.start).limit(3)))
            if job.task == "detective":
                hits += list(db.scalars(base.order_by(Chunk.page.desc(), Chunk.start.desc()).limit(2)))
        if not hits and docid and job.task != "firewall":
            raise HTTPException(422, "No indexed text in this paper. Upload a readable PDF.")
        for item in list({c.id: c for c in hits}.values())[
            : 3 if job.task == "firewall" else 5 if job.task == "timeline" else 10
        ]:
            doc = db.get(Document, item.document_id)
            sources[item.id] = {
                "evidence_id": item.id,
                "paper": item.document_id,
                "title": doc.title,
                "page": item.page,
                "year": doc.year,
                "text": item.text[:3200],
            }
    if not sources and job.task != "firewall":
        raise HTTPException(422, "Add indexed sources first.")
    context["sources"] = list(sources.values())
    return context, sources


def analyze(job, ctx, sources, ask):
    if job.task == "replay":
        from .replay import summarize

        return summarize(sources, ask)
    texts = {k: v["text"] for k, v in sources.items()}
    result = {"status": "unverified", "datasets": [], "source_count": len(texts)}
    if job.task == "radar" and job.dataset_query.strip():
        result["datasets"], result["catalog_available"] = dataset_candidates(job.dataset_query.strip())
        ctx["dataset_candidates"] = result["datasets"]
    witnesses = []
    if job.task != "firewall":
        reply = ask(
            (
                "Start a new oral examination as the specified examiner. There is no student answer yet. In answer introduce only the topic. In next_step ask a single specific question. Do not assess performance."
                if job.task == "defense" and not job.parent
                else GOALS[job.task]
            )
            + " Include title, answer, next_step and witnesses. Each witness needs evidence_id and a short exact quote copied from that source in its original language. Never invent IDs.",
            ctx,
            Answer,
        )
        witnesses = located_witnesses(reply.witnesses, texts)
        result.update(reply.model_dump(exclude={"witnesses"}))
        valid = bool(witnesses) and len(witnesses) == len(reply.witnesses)
        result["status"] = "located" if valid else "unverified"
        if job.task == "twin":
            result.update(status="suggestion", observations=len(ctx["notes"]))
        if job.task == "copilot" and not valid:
            result.update(
                answer="I couldn't locate a complete quotation for this answer. Try a more specific question.",
                status="insufficient",
            )
            witnesses = []
        if job.task == "timeline":
            if len({sources[w.evidence_id]["paper"] for w in witnesses}) == 2 and valid:
                audit = ask(
                    "Independently compare the original evidence. Are population, comparator, metric and conditions compatible and the reported outcomes explicitly opposite? Missing significance alone is not opposition.",
                    {"sources": ctx["sources"]},
                    Scope,
                    strong=True,
                )
                result.update(
                    status="direct_conflict" if audit.compatible and audit.opposite else "scope_review",
                    audit=audit.reason,
                )
            else:
                result.update(status="insufficient", answer="No paired evidence located. A comparison is withheld.")
    if job.task in {"firewall", "deck"}:
        claim = job.prompt if job.task == "firewall" else result["answer"]
        ids = list(dict.fromkeys([w.evidence_id for w in witnesses] + list(texts)))[:3]
        assessment = verify_sources(ask, PASSAGE.sub("", claim), {i: texts[i] for i in ids}) if ids else None
        witnesses = [w for part in assessment.parts for w in part.witnesses] if assessment else []
        result.update(
            title="Sentence check" if job.task == "firewall" else result["title"],
            answer=claim,
            status=assessment.status if assessment else "insufficient",
            audit=assessment.explanation
            if assessment
            else (
                "Numbered references need linked passage IDs. Insert a source from the manuscript editor."
                if ctx.get("unresolved")
                else "No matching passages."
            ),
            parts=[part.model_dump() for part in assessment.parts] if assessment else [],
        )
    refs = []
    for w in witnesses:
        entry = sources[w.evidence_id]
        if not any(v["evidence_id"] == w.evidence_id and v["quote"] == w.quote for v in refs):
            refs.append({k: entry[k] for k in ("evidence_id", "paper", "title", "page", "year")} | {"quote": w.quote})
    result.update(refs=refs, evidence_ids=list(dict.fromkeys(v["evidence_id"] for v in refs)))
    return result


@router.post("/turn")
def turn(pid: str, job: Turn):
    from .main import Session, check_queue_capacity, lock_admission, project_or_404, serialize

    with Session() as db:
        project_or_404(db, pid)
        ctx, sources = collect(db, pid, job)
    if not settings.nvidia_api_key:
        raise HTTPException(503, "Research agents need the configured model service.")
    if settings.serverless:
        throttle("turn", identity.get(), 60, 3600)
    with Session.begin() as db:
        lock_admission(db)
        check_queue_capacity(db)
        now = time.time()
        run = Run(
            project_id=pid,
            objective="Research studio · " + job.task,
            status="running",
            stage="interactive",
            started=now,
            lease_until=now + 300,
            budget=Budget(max_calls=8, max_strong_calls=3, deadline_seconds=240).model_dump(),
        )
        db.add(run)
        db.flush()
        rid = run.id
        emit(db, rid, "retrieval", "Selected project evidence", {"task": job.task, "ids": list(sources)})
    model = ModelRouter(rid)

    def ask(instruction, context, schema, strong=False):
        with Session.begin() as db:
            emit(
                db,
                rid,
                "agent",
                schema.__name__,
                {"role": job.role if job.task == "defense" else job.task, "strong": strong},
            )
        return model.structured(instruction, context, schema, strong=strong)

    try:
        answer = analyze(job, ctx, sources, ask)
        with Session.begin() as db:
            row = db.scalar(select(Run).where(Run.id == rid).with_for_update())
            if row.status != "running":
                raise HTTPException(409, "Turn stopped.")
            body = job.model_dump() | answer
            saved = record(db, pid, "session_turn", body, rid)
            emit(
                db,
                rid,
                "completed",
                "Returned for researcher inspection",
                {"artifact": saved.id, "status": answer["status"]},
            )
            row.status = "completed"
            row.completed = time.time()
            row.lease_until = 0
            return serialize(saved)
    except Exception as exc:
        with Session.begin() as db:
            row = db.get(Run, rid)
            if row.status == "running":
                row.status = "failed"
                row.completed = time.time()
                row.lease_until = 0
                row.error = "This turn could not finish. Retry from the original tool."
                emit(db, rid, "failed", row.error)
        if isinstance(exc, (BudgetExceeded, ProviderUnavailable, httpx.HTTPError, ValueError, KeyError, IndexError)):
            raise HTTPException(503, "The agent could not complete this turn. No answer was accepted.") from None
        raise


class Slide(Contract):
    source: str = Field(max_length=100)
    heading: str = Field(min_length=1, max_length=120)
    note: str = Field(default="", max_length=300)


class Deck(Contract):
    title: str = Field(min_length=1, max_length=140)
    slides: list[Slide] = Field(min_length=1, max_length=16)
    base: str | None = None


@router.post("/deck")
def save_deck(pid: str, item: Deck):
    from .main import Session, lock_admission, project_or_404, serialize

    with Session.begin() as db:
        project_or_404(db, pid)
        lock_admission(db)
        previous = latest(db, pid, "deck")
        if item.base != (previous.id if previous else None):
            raise HTTPException(409, "Reload the latest slide revision before saving.")
        stale = {
            k
            for row in db.scalars(select(Record).where(Record.project_id == pid, Record.kind == "update"))
            for k in row.body.get("affected_ids", [])
        }
        for slide in item.slides:
            row = scoped(db, pid, Record, slide.source)
            if (
                row.kind != "session_turn"
                or row.body.get("task") not in {"deck", "firewall"}
                or row.body.get("status") != "supported"
                or not row.body.get("refs")
                or row.id in stale
            ):
                raise HTTPException(422, "Only supported statements with linked sources can be included.")
            for ref in row.body["refs"]:
                chunk = scoped(db, pid, Chunk, ref["evidence_id"])
                if chunk.document_id != ref["paper"] or " ".join(ref["quote"].split()) not in " ".join(
                    chunk.text.split()
                ):
                    raise HTTPException(409, "Recheck a changed source before presenting.")
        return serialize(record(db, pid, "deck", item.model_dump(), supersedes=item.base))


class Triage(Contract):
    scan: str
    paper: str
    choice: Literal["saved", "dismissed", "unread"]


@router.post("/triage")
def triage(pid: str, choice: Triage):
    from .main import Session, project_or_404, serialize

    with Session.begin() as db:
        project_or_404(db, pid)
        row = scoped(db, pid, Record, choice.scan)
        if row.kind != "scan" or not any(p["external_id"] == choice.paper for p in row.body["papers"]):
            raise HTTPException(404, "Monitor result unavailable.")
        return serialize(record(db, pid, "triage", choice.model_dump()))
