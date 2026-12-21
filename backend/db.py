import time
import uuid
from sqlalchemy import LargeBinary
from sqlalchemy import create_engine, String, Text, Float, JSON, ForeignKey, UniqueConstraint, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from .config import settings


def uid():
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = 'projects'
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(160))
    question: Mapped[str] = mapped_column(Text, default='')
    demo: Mapped[bool] = mapped_column(default=False)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class Document(Base):
    __tablename__ = 'documents'
    __table_args__ = (UniqueConstraint('project_id', 'fingerprint'),)
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    title: Mapped[str] = mapped_column(Text)
    authors: Mapped[list] = mapped_column(JSON, default=list)
    year: Mapped[int] = mapped_column(default=2026)
    source: Mapped[str] = mapped_column(default='Upload')
    url: Mapped[str] = mapped_column(Text, default='')
    doi: Mapped[str] = mapped_column(default='')
    fingerprint: Mapped[str] = mapped_column(String)
    filename: Mapped[str] = mapped_column(default='')
    status: Mapped[str] = mapped_column(default='indexed')
    pages: Mapped[int] = mapped_column(default=0)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class PaperFile(Base):
    __tablename__ = 'paper_files'
    document_id: Mapped[str] = mapped_column(ForeignKey('documents.id', ondelete='CASCADE'), primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary)


class Chunk(Base):
    __tablename__ = 'chunks'
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    document_id: Mapped[str] = mapped_column(ForeignKey('documents.id'))
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[int] = mapped_column(default=0)
    start: Mapped[int] = mapped_column(default=0)
    end: Mapped[int] = mapped_column(default=0)
    embedding: Mapped[list | None] = mapped_column(JSON, nullable=True)
    embedding_model: Mapped[str] = mapped_column(default='')


class Record(Base):
    """Append-only artifact revisions. IDs are deterministic for run outputs."""
    __tablename__ = 'records'
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    kind: Mapped[str] = mapped_column(String, index=True)
    body: Mapped[dict] = mapped_column(JSON)
    run_id: Mapped[str | None] = mapped_column(String, nullable=True)
    supersedes: Mapped[str | None] = mapped_column(String, nullable=True)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class Run(Base):
    __tablename__ = 'runs'
    __table_args__ = (UniqueConstraint('project_id', 'idempotency_key'),)
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    objective: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(default='queued', index=True)
    stage: Mapped[str] = mapped_column(default='queued')
    usage: Mapped[dict] = mapped_column(JSON, default=lambda: {'calls': 0, 'strong_calls': 0, 'tokens': 0})
    budget: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default='')
    idempotency_key: Mapped[str | None] = mapped_column(String, nullable=True)
    lease_until: Mapped[float] = mapped_column(default=0.0)
    created: Mapped[float] = mapped_column(Float, default=time.time)
    started: Mapped[float | None] = mapped_column(Float, nullable=True)
    completed: Mapped[float | None] = mapped_column(Float, nullable=True)


class RunEvent(Base):
    __tablename__ = 'run_events'
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey('runs.id'), index=True)
    kind: Mapped[str] = mapped_column(String)
    message: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created: Mapped[float] = mapped_column(Float, default=time.time)


class SessionToken(Base):
    __tablename__ = 'sessions'
    token_hash: Mapped[str] = mapped_column(String, primary_key=True)
    expires: Mapped[float] = mapped_column(Float)


settings.data_dir.mkdir(exist_ok=True, parents=True)
engine = create_engine(settings.database_url, connect_args={'check_same_thread': False, 'timeout': 30} if settings.database_url.startswith('sqlite') else {}, pool_pre_ping=True)
if settings.database_url.startswith('sqlite'):
    @event.listens_for(engine, 'connect')
    def sqlite_pragmas(connection, _):
        connection.execute('PRAGMA journal_mode=WAL')
        connection.execute('PRAGMA foreign_keys=ON')

Session = sessionmaker(engine, expire_on_commit=False)


def init_db():
    Base.metadata.create_all(engine)


def record(db, project_id, kind, body, run_id=None, key=None, supersedes=None):
    rid = str(uuid.uuid5(uuid.NAMESPACE_URL, f'{run_id}:{kind}:{key}')) if run_id and key else uid()
    existing = db.get(Record, rid)
    if existing:
        return existing
    row = Record(id=rid, project_id=project_id, kind=kind, body=body, run_id=run_id, supersedes=supersedes)
    db.add(row)
    db.flush()
    return row


def emit(db, run_id, kind, message, data=None):
    db.add(RunEvent(run_id=run_id, kind=kind, message=message, data=data or {}))
