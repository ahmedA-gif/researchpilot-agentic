"""Owner operations for the research studios."""

import hashlib
import io
import json
import re
import zipfile
from pathlib import Path
from typing import Literal

import httpx
import pymupdf
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import Field, StrictBool
from sqlalchemy import select
from sqlalchemy.orm import defer

from . import lab
from .config import settings
from .storage import document_path
from .contracts import Contract, RunInput
from .db import Chunk, Document, Record, record
from .exports import _bib_escape
from .intelligence import ROLES, Job, scan
from .sources import page_preview

router = APIRouter(prefix="/api/v1/projects/{pid}/studio")
KINDS = [
    "session_turn", "deck", "triage",
    "analysis",
    "metadata",
    "profile",
    "annotation",
    "draft",
    "watch",
    "scan",
    "scan_error",
    "trial",
    "result",
    "execution_approval",
    "simulation",
    "retrieval_metrics",
]


def latest(db, pid, kind):
    return db.scalar(
        select(Record)
        .where(Record.project_id == pid, Record.kind == kind)
        .order_by(Record.created.desc(), Record.id.desc())
        .limit(1)
    )


def scoped(db, pid, cls, key):
    item = db.get(cls, key)
    if not item or item.project_id != pid:
        raise HTTPException(404, "Source unavailable in this project.")
    return item


@router.get("")
def studio(pid: str):
    from .main import Session, project_or_404, serialize

    with Session() as db:
        project_or_404(db, pid)
        rows = db.scalars(
            select(Record).where(Record.project_id == pid, Record.kind.in_(KINDS)).order_by(Record.created.desc())
        )
        return [serialize(r) for r in rows]


@router.get("/paper/{key}")
def paper(pid: str, key: str, page: int = Query(ge=0, le=100, default=0)):
    from .main import Session, project_or_404

    with Session() as db:
        project_or_404(db, pid)
        doc = scoped(db, pid, Document, key)
        page = max(1, page) if doc.pages else 0
        chunks = db.scalars(
            select(Chunk)
            .options(defer(Chunk.embedding))
            .where(Chunk.project_id == pid, Chunk.document_id == key, Chunk.page == page)
            .order_by(Chunk.start)
        )
        result = {
            "passages": [{"id": c.id, "text": c.text, "start": c.start, "page": c.page} for c in chunks],
            "tables": [],
            "page": page,
        }
        if doc.filename:
            path = document_path(db,doc)
            if page > doc.pages or not path.exists():
                raise HTTPException(404, "Page unavailable.")
            with pymupdf.open(path) as pdf:
                result["tables"] = [t.extract()[:100] for t in pdf[page - 1].find_tables().tables[:8]]
            result["image"] = page_preview(path, page, "")["image"]
        return result


class Note(Contract):
    passage: str
    start: int = Field(ge=0)
    quote: str = Field(min_length=1, max_length=20000)
    note: str = Field(min_length=1, max_length=5000)


@router.post("/annotation")
def annotate(pid: str, note: Note):
    from .main import Session, project_or_404, serialize

    with Session.begin() as db:
        project_or_404(db, pid)
        chunk = scoped(db, pid, Chunk, note.passage)
        if not chunk.text.startswith(note.quote, note.start):
            raise HTTPException(422, "Select an exact passage from the current page.")
        doc = scoped(db, pid, Document, chunk.document_id)
        boxes = []
        if doc.filename:
            path = document_path(db,doc)
            geometry = db.scalar(
                select(Record).where(
                    Record.project_id == pid,
                    Record.kind == "ocr_geometry",
                    Record.body["document_id"].as_string() == doc.id,
                    Record.body["page"].as_integer() == chunk.page,
                )
            )
            boxes = page_preview(path, chunk.page, note.quote, geometry.body["words"] if geometry else None)["boxes"]
        return serialize(
            record(
                db,
                pid,
                "annotation",
                note.model_dump()
                | {"document": doc.id, "page": chunk.page, "offset": chunk.start + note.start, "boxes": boxes},
            )
        )


class Revision(Contract):
    kind: Literal["draft", "profile"]
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(max_length=60000)
    base: str | None = None
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)
    style: Literal["article", "twocolumn", "report"] = "article"


@router.post("/revision")
def edit(pid: str, item: Revision):
    from .main import Session, lock_admission, project_or_404, serialize

    with Session.begin() as db:
        project_or_404(db, pid)
        lock_admission(db)
        prior = latest(db, pid, item.kind)
        if item.base != (prior.id if prior else None):
            raise HTTPException(409, "A newer revision exists. Reload before editing.")
        body = item.model_dump()
        if item.kind == "profile" and len(item.content) > 3000:
            raise HTTPException(422, "Keep approved preferences under 3,000 characters.")
        for key in item.evidence_ids:
            scoped(db, pid, Chunk, key)
        body["markdown"] = "# " + item.title + "\n\n" + item.content
        return serialize(record(db, pid, item.kind, body, supersedes=item.base))


@router.get("/latex/{key}")
def latex(pid: str, key: str):
    from .main import Session, project_or_404

    with Session() as db:
        project_or_404(db, pid)
        draft = scoped(db, pid, Record, key)
        if draft.kind != "draft":
            raise HTTPException(404, "Manuscript revision unavailable.")
        body = draft.body
        fmt = {"article": "{article}", "twocolumn": "[twocolumn]{article}", "report": "{report}"}[body["style"]]
        lines = [
            r"\documentclass" + fmt,
            r"\begin{document}",
            r"\title{" + _bib_escape(body["title"]) + "}",
            r"\maketitle",
        ]
        keys = {}
        for evidence in body["evidence_ids"]:
            chunk = scoped(db, pid, Chunk, evidence)
            keys[evidence] = re.sub("[^a-zA-Z0-9]", "", chunk.document_id)
        for line in body["content"].splitlines():
            rendered = _bib_escape(line.removeprefix("## "))
            for evidence, bibkey in keys.items():
                rendered = rendered.replace("[" + _bib_escape(evidence) + "]", r"\cite{" + bibkey + "}")
            lines.append(r"\section{" + rendered + "}" if line.startswith("## ") else rendered + "\n")
        lines += [r"\bibliographystyle{plain}", r"\bibliography{references}", r"\end{document}"]
        return Response(
            "\n".join(lines),
            media_type="application/x-tex",
            headers={"Content-Disposition": 'attachment; filename="manuscript.tex"'},
        )


@router.post("/jobs", status_code=202)
def create_job(pid: str, job: Job):
    from .main import Session, enqueue_run, project_or_404, serialize

    if job.task == "review" and (not job.roles or set(job.roles) - ROLES.keys() or set(job.roles) == {"meta"}):
        raise HTTPException(422, "Select at least one independent reviewer.")
    with Session.begin() as db:
        project_or_404(db, pid)
        docs = {scoped(db, pid, Chunk, key).document_id for key in job.passages}
        if job.document:
            scoped(db, pid, Document, job.document)
        if job.task == "contradictions" and len(docs) != 2:
            raise HTTPException(422, "Select passages from two distinct papers.")
        objective = f"Research studio · {job.task} · {job.section or job.prompt[:120]}"
        run = enqueue_run(db, pid, RunInput(objective=objective))
        record(db, pid, "studio_request", job.model_dump(), run.id)
        return serialize(run)


class Watch(Contract):
    query: str = Field(min_length=3, max_length=500)
    hours: int = Field(default=24, ge=1, le=720)
    enabled: bool = False


@router.post("/watch")
def watch(pid: str, body: Watch):
    from .main import Session, project_or_404, serialize

    with Session.begin() as db:
        project_or_404(db, pid)
        return serialize(record(db, pid, "watch", body.model_dump()))


@router.post("/scan")
def check(pid: str, body: Watch):
    from .main import Session, project_or_404, serialize

    with Session() as db:
        project_or_404(db, pid)
    try:
        return serialize(scan(pid, body.query, Session))
    except (ValueError, httpx.HTTPError):
        raise HTTPException(502, "OpenAlex search is unavailable. Retry later.") from None


@router.post("/simulate")
def simulate(pid: str, body: lab.Simulation):
    from .main import Session, project_or_404, serialize

    with Session.begin() as db:
        project_or_404(db, pid)
        return serialize(record(db, pid, "simulation", lab.simulate(body)))


@router.post("/prepare")
def prepare(pid: str, body: lab.Trial):
    from .main import Session, project_or_404, serialize

    with Session.begin() as db:
        project_or_404(db, pid)
        return serialize(lab.prepare(db, pid, body))


class Approval(Contract):
    trial: str
    approval: str = Field(min_length=64, max_length=64)
    confirm: StrictBool


@router.post("/execute")
def execute(pid: str, body: Approval):
    from .main import Session, lock_admission, project_or_404, serialize

    if not body.confirm:
        raise HTTPException(422, "Explicit approval required.")
    with Session.begin() as db:
        project_or_404(db, pid)
        lock_admission(db)
        return serialize(lab.execute(db, pid, db.get(Record, body.trial), body.approval))


@router.get("/package/{key}")
def package(pid: str, key: str):
    from .main import Session, project_or_404, serialize

    with Session() as db:
        project_or_404(db, pid)
        result = scoped(db, pid, Record, key)
        if result.kind != "result":
            raise HTTPException(404, "Select a completed experiment.")
        trial = scoped(db, pid, Record, result.body["trial"])
        if hashlib.sha256(lab.RUNNER.read_bytes()).hexdigest() != trial.body["runner_sha256"]:
            raise HTTPException(409, "This result requires an earlier version of the experiment runner.")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("trial.json", json.dumps(trial.body, indent=2))
            archive.writestr("result.json", json.dumps(result.body, indent=2))
            for name, identifier in [("approval", result.body["approval"]), ("passport", trial.body["passport"])]:
                archive.writestr(name + ".json", json.dumps(serialize(scoped(db, pid, Record, identifier)), indent=2))
            archive.write(lab.RUNNER, "experiment_runner.py")
        return Response(
            buffer.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="experiment.zip"'},
        )


class PassageSearch(Contract):
    document: str = Field(default="", max_length=100)
    query: str = Field(min_length=2, max_length=1000)
    strategy: Literal["lexical", "dense", "hybrid"]


@router.post("/search")
def search_passages(pid: str, body: PassageSearch):
    import time

    from .contracts import Budget
    from .db import Run
    from .embedding_index import coverage
    from .main import Session, project_or_404
    from .models import BudgetExceeded, ModelRouter, ProviderUnavailable
    from .sources import retrieve
    from .locations import terms, search_items

    started = time.perf_counter()
    vector = None
    key = hashlib.sha256(json.dumps([settings.model_embed, body.query]).encode()).hexdigest()
    with Session() as db:
        project_or_404(db, pid)
        if body.document:
            scoped(db, pid, Document, body.document)
        if body.strategy != "lexical":
            if not coverage(db, pid)["indexed"]:
                raise HTTPException(409, "No indexed vectors yet. Run an investigation or use keyword search.")
            cached = db.scalar(
                select(Record)
                .where(Record.project_id == pid, Record.kind == "query_vector", Record.body["key"].as_string() == key)
                .limit(1)
            )
            vector = cached.body["vector"] if cached else None
    hit = bool(vector)
    if body.strategy != "lexical" and not vector:
        from .main import check_queue_capacity, lock_admission

        with Session.begin() as db:
            lock_admission(db)
            check_queue_capacity(db)
            run = Run(
                project_id=pid,
                lease_until=time.time() + 120,
                objective="Library query embedding",
                budget=Budget(max_calls=5).model_dump(),
                status="running",
                stage="embedding",
                started=time.time(),
            )
            db.add(run)
            db.flush()
            run_id = run.id
        try:
            vector = ModelRouter(run_id).embed([body.query], input_type="query")[0]
        except (httpx.HTTPError, ProviderUnavailable, BudgetExceeded, ValueError, KeyError, IndexError):
            with Session.begin() as db:
                row = db.get(Run, run_id)
                row.status = "failed"
                row.completed = time.time()
                row.error = "Embedding unavailable"
            raise HTTPException(502, "Query embedding unavailable. Retry or choose keyword search.") from None
        with Session.begin() as db:
            row = db.get(Run, run_id)
            if row.status == "cancelled":
                raise HTTPException(409, "Search cancelled.")
            row.status = "completed"
            row.completed = time.time()
            record(db, pid, "query_vector", {"key": key, "vector": vector}, run_id)
    with Session.begin() as db:
        metrics = {}
        chunks = retrieve(
            db,
            pid,
            body.query,
            document_id=body.document,
            tokenize=terms,
            limit=30,
            query_vector=vector,
            strategy=body.strategy,
            metrics=metrics,
        )
        items = search_items(chunks, body.query, body.strategy)
        if vector and not metrics["vectors"]:
            raise HTTPException(409, "The vector index needs refreshing.")
        metrics.update(query_cache_hit=hit, total_ms=round((time.perf_counter() - started) * 1000, 2))
        record(db, pid, "retrieval_metrics", metrics)
        return {
            "metrics": metrics,
            "items": items,
            "query": body.query,
        }
