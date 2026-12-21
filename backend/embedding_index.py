"""Incremental corpus-wide indexing with durable per-passage cache and run costs."""
import argparse
import json
import math
import time

from sqlalchemy import case, func, or_, select

from .config import settings
from .contracts import Budget
from .db import Chunk, Project, Run, Session, init_db
from .models import ModelRouter


def fill_index(project_id, router, limit, before_write=lambda: None):
    """Save each successful vector independently so a retry can skip it."""
    with Session() as db:
        pending = db.scalars(select(Chunk).where(
            Chunk.project_id == project_id,
            or_(Chunk.embedding_model != settings.model_embed, Chunk.embedding.is_(None)),
        ).order_by(Chunk.document_id, Chunk.page, Chunk.start, Chunk.id).limit(limit)).all()
    for chunk in pending:
        before_write()
        vector = router.embed([chunk.text])[0]
        if not vector or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vector):
            raise ValueError('Embedding provider returned an invalid vector.')
        before_write()
        with Session.begin() as db:
            row = db.get(Chunk, chunk.id)
            if row and row.project_id == project_id and row.text == chunk.text:
                row.embedding = vector
                row.embedding_model = settings.model_embed
    return len(pending)


def coverage(db, project_id):
    total, indexed = db.execute(select(
        func.count(Chunk.id),
        func.coalesce(func.sum(case(
            (Chunk.embedding_model == settings.model_embed, 1), else_=0,
        )), 0),
    ).where(Chunk.project_id == project_id)).one()
    return {'model': settings.model_embed, 'indexed': indexed, 'total': total, 'remaining': total - indexed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project_id')
    parser.add_argument('--max-calls', type=int, choices=range(5, 101), default=25, metavar='5–100')
    args = parser.parse_args()
    if not settings.nvidia_api_key:
        raise SystemExit('Configure NVIDIA_API_KEY before indexing.')
    init_db()
    with Session.begin() as db:
        project = db.get(Project, args.project_id)
        if not project or project.demo:
            raise SystemExit('Choose a live project to index.')
        run = Run(project_id=project.id, objective='Index project corpus embeddings', status='running',
                  stage='indexing', started=time.time(),
                  budget=Budget(max_calls=args.max_calls, max_tokens=500000).model_dump())
        db.add(run)
        db.flush()
        run_id = run.id
    status = 'failed'
    try:
        fill_index(args.project_id, ModelRouter(run_id), args.max_calls)
        status = 'completed'
    except Exception as exc:
        print(f'Indexing paused: {type(exc).__name__}. Saved vectors will be reused.')
    finally:
        with Session.begin() as db:
            run = db.get(Run, run_id)
            run.status = status
            run.completed = time.time()
            print(json.dumps(coverage(db, args.project_id) | {'run_id': run_id, 'usage': run.usage}))
    if status != 'completed':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
