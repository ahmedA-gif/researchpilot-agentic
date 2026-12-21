"""ResearchPilot application API. The pilot has one authenticated owner workspace.

Artifacts are always resolved within their project; decisions append ledger events
rather than rewriting a source artifact. External connector results are untrusted.
"""
import asyncio
import os
import hashlib
import json
import re
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Query, Header
from fastapi.responses import JSONResponse, Response, StreamingResponse, FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, func, inspect, delete, update
from sqlalchemy.exc import IntegrityError

from .config import settings
from .storage import document_path
from .contracts import ProjectInput, RunInput, Action, Budget
from .db import Session, Project, Document, Chunk, Record, Run, RunEvent, SessionToken, init_db, record, emit
from .handoffs import messages_for_run
from .embedding_index import coverage
from .sources import search_literature, import_paper, ingest_pdf, retrieve, find_resources, resolve_doi, page_preview


API = '/api/v1'
COOKIE = 'researchpilot_session'
TERMINAL = {'completed', 'failed', 'cancelled', 'needs_review'}
password_hasher = PasswordHasher()
login_attempts: dict[str, deque] = defaultdict(deque)


def serialize(row):
    return {column.key: getattr(row, column.key) for column in inspect(row).mapper.column_attrs}


def project_or_404(db, project_id):
    row = db.get(Project, project_id)
    if not row or row.demo:
        raise HTTPException(404, 'Project not found.')
    return row


def artifact_or_404(db, project_id, artifact_id):
    project_or_404(db, project_id)
    row = db.scalar(select(Record).where(Record.id == artifact_id, Record.project_id == project_id))
    if not row or row.kind in {'member', 'query_vector'}:
        raise HTTPException(404, 'Artifact not found in this project.')
    return row


def run_or_404(db, run_id):
    row = db.get(Run, run_id)
    if not row:
        raise HTTPException(404, 'Investigation not found.')
    project_or_404(db, row.project_id)
    return row


def local_development(request):
    return settings.app_env == 'development' and not settings.pilot_password and request.client and request.client.host in {'127.0.0.1', '::1', 'testclient'}


def authenticated(request):
    if local_development(request):
        return True
    token = request.cookies.get(COOKIE, '')
    if not token:
        return False
    with Session() as db:
        session = db.get(SessionToken, hashlib.sha256(token.encode()).hexdigest())
        return bool(session and session.expires > time.time())


@asynccontextmanager
async def lifespan(app):
    if settings.app_env != 'development' and (not settings.pilot_password or not settings.cookie_secure):
        raise RuntimeError('Production requires PILOT_PASSWORD and COOKIE_SECURE=true behind HTTPS.')
    init_db()
    app.state.password_hash = password_hasher.hash(settings.pilot_password) if settings.pilot_password else None
    worker = None
    if settings.inline_worker:
        from .worker import start_worker
        worker = start_worker()
    yield
    if worker:
        from .worker import stop_worker
        stop_worker(worker)


app = FastAPI(title='ResearchPilot', version='0.1.0', lifespan=lifespan)


@app.middleware('http')
async def security(request: Request, call_next):
    if request.url.path.startswith(API):
        if request.method not in {'GET', 'HEAD', 'OPTIONS'}:
            allowed = {settings.allowed_origin, str(request.base_url).rstrip('/')}
            if settings.app_env == 'development':
                allowed.update({'http://localhost:5173', 'http://127.0.0.1:5173'})
            origin = request.headers.get('origin')
            if origin and origin.rstrip('/') not in allowed:
                return JSONResponse({'detail': 'Request origin is not allowed.'}, status_code=403)
            if request.headers.get('x-requested-with') != 'ResearchPilot':
                return JSONResponse({'detail': 'Missing application request header.'}, status_code=403)
        public = {f'{API}/guest-room', f'{API}/auth/login', f'{API}/auth/session', f'{API}/system/health'}
        if request.url.path not in public and not authenticated(request):
            return JSONResponse({'detail': 'Sign in to access this workspace.'}, status_code=401)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    if request.url.path.startswith(API):
        response.headers['Cache-Control'] = 'no-store'
    return response


def trusted_hosts():
    origin = urlparse(settings.allowed_origin)
    hostname = origin.hostname
    if origin.scheme not in {'http', 'https'} or not hostname or '*' in hostname:
        raise RuntimeError('ALLOWED_ORIGIN must name one explicit http(s) application host.')
    if settings.app_env != 'development':
        domains = [hostname]
        if settings.serverless:
            domains.extend(os.environ.get(k) for k in ('VERCEL_URL','VERCEL_PROJECT_PRODUCTION_URL','VERCEL_BRANCH_URL') if os.environ.get(k))
        return domains
    return sorted({'127.0.0.1', 'localhost', 'testserver', hostname})


# Outer middleware rejects hostile Host headers before passwordless loopback auth.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=trusted_hosts(), www_redirect=False)


class LoginInput(BaseModel):
    password: str = Field(min_length=1, max_length=1024)


@app.get(f'{API}/auth/session')
def auth_session(request: Request):
    return {'authenticated': authenticated(request), 'local_development': bool(local_development(request))}


@app.post(f'{API}/auth/login')
def login(body: LoginInput, request: Request):
    address = request.client.host if request.client else 'unknown'
    attempts = login_attempts[address]
    while attempts and attempts[0] < time.time() - 300:
        attempts.popleft()
    if len(attempts) >= 10:
        raise HTTPException(429, 'Too many sign-in attempts. Try again in five minutes.')
    attempts.append(time.time())
    hashed = getattr(app.state, 'password_hash', None)
    if not hashed:
        raise HTTPException(401, 'Password sign-in is not configured.')
    try:
        password_hasher.verify(hashed, body.password)
    except VerifyMismatchError:
        raise HTTPException(401, 'Incorrect password.') from None
    token = secrets.token_urlsafe(40)
    with Session.begin() as db:
        db.execute(delete(SessionToken).where(SessionToken.expires < time.time()))
        db.add(SessionToken(token_hash=hashlib.sha256(token.encode()).hexdigest(), expires=time.time() + 43200))
    attempts.clear()
    response = JSONResponse({'authenticated': True})
    response.set_cookie(COOKIE, token, max_age=43200, httponly=True, secure=settings.cookie_secure, samesite='strict')
    return response


@app.post(f'{API}/auth/logout')
def logout(request: Request):
    token = request.cookies.get(COOKIE, '')
    with Session.begin() as db:
        db.execute(delete(SessionToken).where(SessionToken.token_hash == hashlib.sha256(token.encode()).hexdigest()))
    response = JSONResponse({'authenticated': False})
    response.delete_cookie(COOKIE)
    return response


@app.get(f'{API}/system/health')
def health():
    with Session() as db:
        db.execute(select(1))
    return {'status': 'ok', 'version': '0.1.0', 'storage': 'postgresql' if settings.database_url.startswith('postgres') else 'sqlite'}


@app.get(f'{API}/system/models')
def models():
    configured = bool(settings.nvidia_api_key)
    return {'configured': configured, 'provider': 'NVIDIA', 'status': 'configured' if configured else 'not_configured', 'models': [
        {'capability': 'reasoning', 'model': settings.model_reasoning, 'configured': configured},
        {'capability': 'vision', 'model': settings.model_vision, 'configured': configured},
        {'capability': 'extraction', 'model': settings.model_fast, 'configured': configured},
        {'capability': 'embedding', 'model': settings.model_embed, 'configured': configured},
        {'capability': 'reranking', 'model': settings.model_rerank, 'configured': configured and bool(settings.nvidia_rerank_url)},
    ], 'note': 'Configured endpoints are not a health guarantee. Runtime failures remain visible in the investigation timeline.'}


@app.get(f'{API}/projects')
def list_projects():
    with Session() as db:
        return [serialize(p) for p in db.scalars(select(Project).where(Project.demo.is_(False)).order_by(Project.created)).all()]


@app.post(f'{API}/projects', status_code=201)
def create_project(body: ProjectInput):
    with Session.begin() as db:
        project = Project(name=body.name.strip(), question=body.question.strip())
        if len(project.name) < 2:
            raise HTTPException(422, 'Enter a project name.')
        db.add(project)
        db.flush()
        return serialize(project)


def project_snapshot(db, project_id):
    project = project_or_404(db, project_id)
    result = {'project': serialize(project), 'documents': [serialize(d) for d in db.scalars(select(Document).where(Document.project_id == project_id).order_by(Document.created.desc()))], 'runs': [serialize(r) for r in db.scalars(select(Run).where(Run.project_id == project_id).order_by(Run.created.desc()))]}
    mapping = {'claim': 'claims', 'gap': 'gaps', 'review': 'reviews', 'report': 'reports', 'experiment': 'experiments', 'resource': 'resources', 'update': 'updates', 'decision': 'decisions', 'plan': 'plans'}
    records = db.scalars(select(Record).where(Record.project_id == project_id, Record.kind.in_(list(mapping))).order_by(Record.created)).all()
    result.update({plural: [] for plural in mapping.values()})
    decisions = {r.body.get('artifact_id'): r for r in records if r.kind == 'decision'}
    superseded = {r.supersedes for r in records if r.supersedes}
    stale_ids = {aid for r in records if r.kind == 'update' for aid in r.body.get('affected_ids', [])}
    for row in records:
        if row.kind not in mapping:
            continue
        data = serialize(row)
        data['body'] = dict(data['body'])
        data['superseded'] = row.id in superseded
        data['needs_revalidation'] = row.id in stale_ids
        if row.id in decisions:
            data['decision'] = decisions[row.id].body['action']
        result[mapping[row.kind]].append(data)
    return result


@app.get(f'{API}/projects/{{project_id}}/snapshot')
def snapshot(project_id: str):
    with Session() as db:
        return project_snapshot(db, project_id)


class ConstraintsInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    constraints: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(max_length=20)
    base_revision: str | None = Field(default=None, max_length=100)

    @field_validator('constraints')
    @classmethod
    def trim_constraints(cls, items):
        cleaned = [item.strip() for item in items]
        if any(not item for item in cleaned):
            raise ValueError('Constraints cannot contain blank entries.')
        return list(dict.fromkeys(cleaned))


def latest_constraints(db, project_id):
    return db.scalar(select(Record).where(Record.project_id == project_id, Record.kind == 'constraints').order_by(Record.created.desc(), Record.id.desc()).limit(1))


def constraints_view(row):
    return {'revision': row.id if row else None, 'constraints': row.body.get('constraints', []) if row else [], 'approved_by': 'researcher' if row else None, 'updated_at': row.created if row else None}


@app.get(f'{API}/projects/{{project_id}}/constraints')
def get_constraints(project_id: str):
    with Session() as db:
        project_or_404(db, project_id)
        return constraints_view(latest_constraints(db, project_id))


@app.put(f'{API}/projects/{{project_id}}/constraints')
def set_constraints(project_id: str, body: ConstraintsInput):
    with Session.begin() as db:
        project_or_404(db, project_id)
        lock_admission(db)
        previous = latest_constraints(db, project_id)
        current_revision = previous.id if previous else None
        if 'base_revision' in body.model_fields_set and body.base_revision != current_revision:
            raise HTTPException(409, 'Project constraints changed. Reload them before saving your revision.')
        if previous and previous.body.get('constraints') == body.constraints:
            return constraints_view(previous)
        saved = record(db, project_id, 'constraints', {'constraints': body.constraints, 'status': 'approved', 'approved_by': 'researcher', 'schema_version': '1.0'}, supersedes=current_revision)
        return constraints_view(saved)


@app.get(f'{API}/projects/{{project_id}}/memory')
def project_memory(project_id: str):
    with Session() as db:
        project_or_404(db, project_id)
        records = db.scalars(select(Record).where(Record.project_id == project_id, Record.kind.in_(['lesson', 'claim', 'decision'])).order_by(Record.created.desc())).all()
        superseded = set(db.scalars(select(Record.supersedes).where(Record.project_id == project_id, Record.supersedes.is_not(None))))
        return {
            'episodic': [serialize(row) for row in records if row.kind == 'lesson'],
            'semantic': [serialize(row) for row in records if row.kind == 'claim' and row.body.get('status') == 'supported' and not row.body.get('demo') and row.id not in superseded],
            'normative': {'constraints': constraints_view(latest_constraints(db, project_id)), 'approvals': [serialize(row) for row in records if row.kind == 'decision']},
        }


def lock_admission(db):
    """A no-op write serializes pilot queue admissions on SQLite and PostgreSQL."""
    first_id = db.scalar(select(Project.id).order_by(Project.created).limit(1))
    if first_id:
        db.execute(update(Project).where(Project.id == first_id).values(name=Project.name))


def check_queue_capacity(db):
    active = db.scalar(select(func.count()).select_from(Run).where(Run.status.in_(['queued', 'running'])))
    if active >= 3:
        raise HTTPException(429, 'Three investigations are already queued or running. Wait for one to finish.')


def enqueue_run(db, project_id, body, idempotency_key=None):
    project_or_404(db, project_id)
    if not settings.nvidia_api_key:
        raise HTTPException(503, 'Configure NVIDIA_API_KEY on the server to start a live investigation.')
    lock_admission(db)
    if idempotency_key:
        existing = db.scalar(select(Run).where(Run.project_id == project_id, Run.idempotency_key == idempotency_key))
        if existing:
            if existing.objective != body.objective or existing.budget != body.budget.model_dump():
                raise HTTPException(409, 'This idempotency key belongs to a different investigation request.')
            return existing
    check_queue_capacity(db)
    run = Run(project_id=project_id, objective=body.objective, budget=body.budget.model_dump(), idempotency_key=idempotency_key)
    db.add(run)
    db.flush()
    emit(db, run.id, 'queued', 'Investigation queued for the research worker.')
    return run


@app.post(f'{API}/projects/{{project_id}}/runs', status_code=202)
def create_run(project_id: str, body: RunInput, idempotency_key: str | None = Header(default=None, max_length=160)):
    try:
        with Session.begin() as db:
            return serialize(enqueue_run(db, project_id, body, idempotency_key))
    except IntegrityError:
        with Session() as db:
            existing = db.scalar(select(Run).where(Run.project_id == project_id, Run.idempotency_key == idempotency_key))
            if existing and existing.objective == body.objective and existing.budget == body.budget.model_dump():
                return serialize(existing)
        raise HTTPException(409, 'Concurrent request conflict. Retry with a new idempotency key.') from None


@app.get(f'{API}/runs/{{run_id}}')
def get_run(run_id: str):
    with Session() as db:
        return serialize(run_or_404(db, run_id))


@app.get(f'{API}/runs/{{run_id}}/timeline')
def timeline(run_id: str):
    with Session() as db:
        run_or_404(db, run_id)
        return [serialize(e) for e in db.scalars(select(RunEvent).where(RunEvent.run_id == run_id).order_by(RunEvent.id))]


@app.get(f'{API}/runs/{{run_id}}/handoffs')
def run_handoffs(run_id: str):
    with Session() as db:
        return messages_for_run(db, run_or_404(db, run_id))


@app.get(f'{API}/runs/{{run_id}}/events')
async def stream_events(run_id: str, request: Request, last_event_id: str | None = Header(default=None)):
    with Session() as db:
        run_or_404(db, run_id)
    try:
        cursor = max(0, int(last_event_id or 0))
    except ValueError:
        raise HTTPException(422, 'Last-Event-ID must be a non-negative integer.') from None
    async def stream():
        nonlocal cursor
        while not await request.is_disconnected():
            with Session() as db:
                run = run_or_404(db, run_id)
                events = db.scalars(select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.id > cursor).order_by(RunEvent.id).limit(100)).all()
                for item in events:
                    cursor = item.id
                    yield f'id: {item.id}\nevent: progress\ndata: {json.dumps(serialize(item))}\n\n'
                if run.status in TERMINAL and len(events) < 100:
                    yield f'event: complete\ndata: {json.dumps({"status": run.status})}\n\n'
                    break
            yield ': heartbeat\n\n'
            await asyncio.sleep(1)
    return StreamingResponse(stream(), media_type='text/event-stream', headers={'X-Accel-Buffering': 'no'})


@app.post(f'{API}/runs/{{run_id}}/actions')
def run_action(run_id: str, body: Action):
    with Session.begin() as db:
        run = run_or_404(db, run_id)
        if body.action in {'approve', 'reject'}:
            if not body.artifact_id:
                raise HTTPException(422, 'Select an artifact to review.')
            artifact = artifact_or_404(db, run.project_id, body.artifact_id)
            if artifact.run_id != run_id:
                raise HTTPException(404, 'Artifact does not belong to this investigation.')
            return decide_artifact(db, run.project_id, body.artifact_id, body.action)
        if body.action == 'cancel':
            if run.status not in TERMINAL:
                run.status = 'cancelled'
                run.completed = time.time()
                emit(db, run.id, 'cancelled', 'The researcher cancelled this investigation.')
        else:
            lock_admission(db)
            if run.status not in {'failed', 'needs_review'}:
                raise HTTPException(409, 'Only a failed or interrupted investigation can be resumed.')
            if run.status == 'needs_review' and not run.error:
                raise HTTPException(409, 'This investigation finished and is ready for review. Start a follow-up to investigate further.')
            if run.lease_until > time.time():
                raise HTTPException(409, 'The worker is still releasing this investigation. Try again shortly.')
            if run.usage['calls'] >= run.budget['max_calls'] or run.usage['tokens'] >= run.budget['max_tokens']:
                raise HTTPException(409, 'The budget is exhausted. Start a new investigation with a revised budget.')
            if run.started and time.time() - run.started > run.budget['deadline_seconds']:
                raise HTTPException(409, 'The deadline has expired. Start a new investigation.')
            check_queue_capacity(db)
            run.status = 'queued'
            run.error = ''
            run.completed = None
            emit(db, run.id, 'resumed', 'Investigation queued to resume from its checkpoint.')
        return serialize(run)


class ArtifactAction(BaseModel):
    action: Literal['approve', 'reject', 'challenge', 'compile']


def decide_artifact(db, project_id, artifact_id, action):
    from .workflow import corpus_fingerprint
    lock_admission(db)
    artifact = artifact_or_404(db, project_id, artifact_id)
    if artifact.kind != 'gap':
        raise HTTPException(422, 'Only gap hypotheses can receive research-direction approval.')
    if db.scalar(select(Record.id).where(Record.supersedes == artifact_id)):
        raise HTTPException(409, 'A newer revision exists. Review the current artifact.')
    stale = db.scalars(select(Record).where(Record.project_id == project_id, Record.kind == 'update', Record.created > artifact.created)).all()
    if action == 'approve' and any(artifact_id in update.body.get('affected_ids', []) for update in stale):
        raise HTTPException(409, 'The corpus changed after this hypothesis. Challenge it again before approval.')
    if action == 'approve' and artifact.body.get('counter_search', {}).get('status') != 'complete':
        raise HTTPException(409, 'Complete a counter-search before approving this hypothesis.')
    if action == 'approve' and artifact.body.get('status') == 'weakened':
        raise HTTPException(409, 'Counter-evidence weakened this hypothesis. Challenge a revised direction before approval.')
    if action == 'approve' and artifact.body.get('corpus_fingerprint') != corpus_fingerprint(db, project_id):
        raise HTTPException(409, 'The evidence snapshot changed. Challenge this hypothesis again before approval.')
    constraints = latest_constraints(db, project_id)
    constraints_revision = constraints.id if constraints else None
    if action == 'approve' and artifact.body.get('constraints_revision_id') != constraints_revision:
        raise HTTPException(409, 'Project constraints changed. Reinvestigate this hypothesis under the current requirements.')
    fingerprint = corpus_fingerprint(db, project_id)
    prior_decisions = db.scalars(select(Record).where(Record.project_id == project_id, Record.kind == 'decision').order_by(Record.created.desc())).all()
    prior = next((row for row in prior_decisions if row.body.get('artifact_id') == artifact_id), None)
    decision = prior if prior and prior.body.get('action') == action and prior.body.get('corpus_fingerprint') == fingerprint and prior.body.get('constraints_revision_id') == constraints_revision else record(db, project_id, 'decision', {'artifact_id': artifact_id, 'artifact_revision': artifact_id, 'action': action, 'corpus_fingerprint': fingerprint, 'constraints_revision_id': constraints_revision}, run_id=artifact.run_id)
    result = {'decision': serialize(decision)}
    if action == 'approve':
        if not settings.nvidia_api_key:
            raise HTTPException(503, 'Configure NVIDIA_API_KEY to compile an experiment proposal.')
        result['run'] = serialize(queue_experiment(db, project_id, artifact_id))
    return result


def queue_experiment(db, project_id, artifact_id):
    from .workflow import enqueue_experiment, corpus_fingerprint
    lock_admission(db)
    if not settings.nvidia_api_key:
        raise HTTPException(503, 'Configure NVIDIA_API_KEY to compile an experiment proposal.')
    artifact = artifact_or_404(db, project_id, artifact_id)
    if artifact.kind != 'gap':
        raise HTTPException(409, 'Compile experiments from an approved live research gap.')
    constraints = latest_constraints(db, project_id)
    constraints_revision = constraints.id if constraints else None
    if artifact.body.get('constraints_revision_id') != constraints_revision:
        raise HTTPException(409, 'Project constraints changed. Reinvestigate this hypothesis before compilation.')
    decisions = db.scalars(select(Record).where(Record.project_id == project_id, Record.kind == 'decision').order_by(Record.created.desc())).all()
    decision = next((row for row in decisions if row.body.get('artifact_id') == artifact_id), None)
    if not decision or decision.body.get('action') != 'approve' or decision.body.get('corpus_fingerprint') != corpus_fingerprint(db, project_id) or decision.body.get('constraints_revision_id') != constraints_revision:
        raise HTTPException(409, 'Approve this gap against the current corpus before compiling an experiment.')
    requests = db.scalars(select(Record).where(Record.project_id == project_id, Record.kind == 'experiment_request', Record.created >= decision.created).order_by(Record.created.desc())).all()
    prior = next((row for row in requests if row.body.get('gap_id') == artifact_id), None)
    if prior:
        previous_run = db.get(Run, prior.run_id)
        if previous_run and previous_run.status not in {'failed', 'cancelled'}:
            return previous_run
    check_queue_capacity(db)
    return enqueue_experiment(db, project_id, artifact_id)


@app.post(f'{API}/projects/{{project_id}}/artifacts/{{artifact_id}}/actions')
def artifact_action(project_id: str, artifact_id: str, body: ArtifactAction):
    with Session.begin() as db:
        artifact = artifact_or_404(db, project_id, artifact_id)
        if body.action == 'challenge':
            if artifact.kind != 'gap':
                raise HTTPException(422, 'Only research gap hypotheses can be challenged.')
            if db.scalar(select(Record.id).where(Record.supersedes == artifact_id)):
                raise HTTPException(409, 'Challenge the latest hypothesis revision.')
            lock_admission(db)
            requests = db.scalars(select(Record).where(Record.project_id == project_id, Record.kind == 'challenge_request'))
            for previous in requests:
                if previous.body.get('artifact_id') == artifact_id:
                    active = db.get(Run, previous.run_id)
                    if active and active.status in {'queued', 'running'}:
                        return {'run': serialize(active)}
            title = artifact.body.get('title', '')
            objective = f'Challenge this research gap with counter-evidence: {title}. {artifact.body.get("description", "")}'
            run = enqueue_run(db, project_id, RunInput(objective=objective[:3000]))
            record(db, project_id, 'challenge_request', {'artifact_id': artifact_id}, run_id=run.id)
            return {'run': serialize(run)}
        if body.action == 'compile':
            return {'run': serialize(queue_experiment(db, project_id, artifact_id))}
        return decide_artifact(db, project_id, artifact_id, body.action)


class PaperInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    external_id: str = Field(min_length=1, max_length=300)
    institutions: list[str] = Field(default_factory=list, max_length=50)
    topics: list[str] = Field(default_factory=list, max_length=10)
    references: list[str] = Field(default_factory=list, max_length=300)
    title: str = Field(min_length=1, max_length=1000)
    authors: list[str] = Field(default_factory=list, max_length=50)
    year: int = Field(default=0, ge=0, le=2100)
    doi: str = Field(default='', max_length=300)
    url: str = Field(default='', max_length=2000)
    abstract: str = Field(default='', max_length=20000)
    source: str = Field(default='OpenAlex', max_length=100)

    @field_validator('url')
    @classmethod
    def safe_link(cls, value):
        if value and urlparse(value).scheme != 'https':
            raise ValueError('Source links must use HTTPS.')
        return value

    @field_validator('doi')
    @classmethod
    def safe_doi(cls, value):
        normalized = value.removeprefix('https://doi.org/').strip()
        if normalized and not re.fullmatch(r'10\.\d{4,9}/\S+', normalized):
            raise ValueError('Enter a valid DOI identifier or https://doi.org/ link.')
        return normalized


@app.get(f'{API}/projects/{{project_id}}/search')
def search(project_id: str, q: str = Query(min_length=3, max_length=500)):
    with Session() as db:
        project_or_404(db, project_id)
    try:
        from .locations import locate
        papers = search_literature(q)
        highlights = {p['external_id']: locate(p.get('abstract') or '', q) for p in papers}
        return {'papers': papers, 'highlights':highlights, 'query': q, 'retrieved_at': time.time()}
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, 'The literature source is unavailable. Try again or upload a PDF.') from None


@app.post(f'{API}/projects/{{project_id}}/documents/import', status_code=201)
def import_document(project_id: str, body: PaperInput):
    with Session.begin() as db:
        project_or_404(db, project_id)
        return serialize(import_paper(db, project_id, body.model_dump()))


@app.get(f'{API}/projects/{{project_id}}/doi')
def resolve_document_doi(project_id: str, doi: str = Query(min_length=5, max_length=300)):
    with Session() as db:
        project_or_404(db, project_id)
    try:
        return {'paper': resolve_doi(doi), 'retrieved_at': time.time()}
    except ValueError:
        raise HTTPException(422, 'Enter a valid DOI identifier or https://doi.org/ link.') from None
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(404, 'Crossref could not find this DOI.') from None
        raise HTTPException(502, 'Crossref is unavailable. Try again shortly.') from None
    except httpx.HTTPError:
        raise HTTPException(502, 'Crossref is unavailable. Try again shortly.') from None


@app.post(f'{API}/projects/{{project_id}}/documents', status_code=201)
def upload_document(project_id: str, file: UploadFile = File()):
    data = file.file.read(25 * 1024 * 1024 + 1)
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(413, 'PDF uploads are limited to 25 MB.')
    try:
        with Session.begin() as db:
            project_or_404(db, project_id)
            return serialize(ingest_pdf(db, project_id, data, Path(file.filename or 'document.pdf').name))
    except (ValueError, RuntimeError):
        raise HTTPException(422, 'Could not read this PDF. Use an unlocked PDF with at most 100 pages.') from None


@app.get(f'{API}/projects/{{project_id}}/documents/{{document_id}}/file')
def document_file(project_id: str, document_id: str):
    with Session() as db:
        project_or_404(db, project_id)
        doc = db.scalar(select(Document).where(Document.id == document_id, Document.project_id == project_id))
        if not doc or not doc.filename:
            raise HTTPException(404, 'No uploaded PDF is available for this source.')
        path = document_path(db,doc)
        if not path.is_file():
            raise HTTPException(404, 'The source file is unavailable.')
        return FileResponse(path, media_type='application/pdf', content_disposition_type='inline')


@app.get(f'{API}/projects/{{project_id}}/evidence/{{evidence_id}}')
def evidence(project_id: str, evidence_id: str):
    with Session() as db:
        project_or_404(db, project_id)
        chunk = db.scalar(select(Chunk).where(Chunk.id == evidence_id, Chunk.project_id == project_id))
        if not chunk:
            raise HTTPException(404, 'Evidence not found in this project.')
        result = serialize(chunk)
        result.pop('embedding', None)
        result['document'] = serialize(db.get(Document, chunk.document_id))
        return result


@app.get(f'{API}/projects/{{project_id}}/evidence/{{evidence_id}}/preview')
def evidence_preview(project_id: str, evidence_id: str, claim_id: str | None = Query(default=None, max_length=100),
                     quote_index: int = Query(default=0, ge=0, le=72),
                     start: int | None = Query(default=None,ge=0), end: int | None = Query(default=None,ge=1)):
    with Session() as db:
        project_or_404(db, project_id)
        chunk = db.scalar(select(Chunk).where(Chunk.id == evidence_id, Chunk.project_id == project_id))
        if not chunk or not chunk.page:
            raise HTTPException(404, 'This evidence has no uploaded PDF page.')
        doc = db.get(Document, chunk.document_id)
        if not doc or doc.project_id != project_id or not doc.filename:
            raise HTTPException(404, 'The source file is unavailable.')
        path = document_path(db,doc)
        quote = ''
        words = None
        if start is not None or end is not None:
            if claim_id or start is None or end is None or not start < end <= len(chunk.text) or end-start>600:
                raise HTTPException(422,'Invalid search location.')
            quote=chunk.text[start:end]
        if claim_id:
            claim = artifact_or_404(db, project_id, claim_id)
            if claim.kind not in ('claim','analysis') or chunk.id not in claim.body.get('evidence_ids', []):
                raise HTTPException(404, 'Claim is not linked to this passage.')
            saved_quotes = claim.body.get('evidence_quotes')
            if saved_quotes is None:
                quote = claim.body.get('quote') or ''
            else:
                quotes = saved_quotes.get(chunk.id, [])
                if quote_index >= len(quotes):
                    raise HTTPException(404, 'Quotation not found for this passage.')
                quote = quotes[quote_index]
            if ' '.join(quote.split()) not in ' '.join(chunk.text.split()):
                quote = ''
        if quote:
            geometry = db.scalar(select(Record).where(
                Record.project_id == project_id, Record.kind == 'ocr_geometry',
                Record.body['document_id'].as_string() == doc.id, Record.body['page'].as_integer() == chunk.page,
            ))
            if geometry:
                words = geometry.body['words']
    if not path.is_file():
        raise HTTPException(404, 'The source file is unavailable.')
    try:
        return page_preview(path, chunk.page, quote, words)
    except (ValueError, RuntimeError):
        raise HTTPException(422, 'The source page could not be rendered.') from None


@app.get(f'{API}/projects/{{project_id}}/embedding-index')
def embedding_coverage(project_id: str):
    with Session() as db:
        project_or_404(db, project_id)
        return coverage(db, project_id)


@app.get(f'{API}/projects/{{project_id}}/retrieve')
def retrieval(project_id: str, q: str = Query(min_length=2, max_length=1000)):
    with Session() as db:
        project_or_404(db, project_id)
        metrics = {}
        chunks = retrieve(db, project_id, q, metrics=metrics)
        return {'evidence': [{'id': c.id, 'document_id': c.document_id, 'text': c.text, 'page': c.page} for c in chunks], 'strategy': 'lexical_bm25', 'metrics': metrics}


@app.get(f'{API}/projects/{{project_id}}/graph')
def graph(project_id: str):
    with Session() as db:
        project_or_404(db, project_id)
        docs = db.scalars(select(Document).where(Document.project_id == project_id)).all()
        chunks = {c.id: c for c in db.scalars(select(Chunk).where(Chunk.project_id == project_id))}
        records = db.scalars(select(Record).where(Record.project_id == project_id, Record.kind.in_(['claim', 'gap']))).all()
        nodes = [{'id': d.id, 'kind': 'document', 'label': d.title} for d in docs]
        nodes += [{'id': r.id, 'kind': r.kind, 'label': r.body.get('title') or r.body.get('statement', ''), 'status': r.body.get('status', 'candidate')} for r in records]
        edges = []
        node_ids = {node['id'] for node in nodes}
        for row in records:
            for evidence_id in row.body.get('evidence_ids', []):
                chunk = chunks.get(evidence_id)
                if chunk:
                    edges.append({'source': chunk.document_id, 'target': row.id, 'relation': row.body.get('status', 'candidate'), 'evidence_id': evidence_id})
            for evidence_id in row.body.get('counter_evidence', []):
                chunk = chunks.get(evidence_id) if isinstance(evidence_id, str) else None
                if chunk:
                    edges.append({'source': chunk.document_id, 'target': row.id, 'relation': 'counter_search', 'evidence_id': evidence_id})
            if row.supersedes in node_ids:
                edges.append({'source': row.id, 'target': row.supersedes, 'relation': 'supersedes'})
            for claim_id in row.body.get('claim_ids', []):
                if claim_id in node_ids:
                    edges.append({'source': claim_id, 'target': row.id, 'relation': 'motivates'})
        return {'nodes': nodes, 'edges': edges}


@app.get(f'{API}/projects/{{project_id}}/artifacts/{{artifact_id}}')
def export_artifact(project_id: str, artifact_id: str, format: Literal['md', 'markdown', 'json', 'pdf', 'bib', 'bibtex'] = 'json'):
    from .exports import render_artifact
    with Session() as db:
        artifact_or_404(db, project_id, artifact_id)
        data, media_type, filename = render_artifact(db, project_id, artifact_id, format)
        return Response(data, media_type=media_type, headers={'Content-Disposition': f'attachment; filename="{filename}"'})


class QueryInput(BaseModel):
    query: str = Field(min_length=3, max_length=500)


@app.post(f'{API}/projects/{{project_id}}/resources')
def resources(project_id: str, body: QueryInput):
    with Session() as db:
        project_or_404(db, project_id)
    result = find_resources(body.query)
    with Session.begin() as db:
        for item in result['resources']:
            record(db, project_id, 'resource', {**item, 'query': body.query, 'retrieved_at': time.time()})
    return result


@app.post(f'{API}/projects/{{project_id}}/updates', status_code=202)
def revalidate(project_id: str):
    with Session.begin() as db:
        project = project_or_404(db, project_id)
        run = enqueue_run(db, project_id, RunInput(objective=f'Revalidate the current evidence and research gaps after changes to the corpus. Research question: {project.question}'[:3000]))
        return serialize(run)


@app.get(f'{API}/projects/{{project_id}}/updates')
def list_updates(project_id: str):
    with Session() as db:
        project_or_404(db, project_id)
        return [serialize(row) for row in db.scalars(select(Record).where(Record.project_id == project_id, Record.kind == 'update').order_by(Record.created.desc()))]


if settings.serverless:
    from .hosted import register
    register(app)

from . import studio, rooms

app.include_router(studio.router)
app.include_router(rooms.router)


@app.get('/{path:path}', include_in_schema=False)
def frontend(path: str):
    if path.startswith('api/'):
        raise HTTPException(404, 'API route not found.')
    root = (Path(__file__).resolve().parent.parent / 'dist').resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root):
        raise HTTPException(404, 'File not found.')
    if target.is_file():
        return FileResponse(target)
    index = root / 'index.html'
    if index.is_file():
        return FileResponse(index)
    raise HTTPException(404, 'Frontend not built. Run npm run dev or npm run build.')
