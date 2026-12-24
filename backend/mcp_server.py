"""Trusted-local MCP adapter. Run with MCP_PROJECT_ID and explicit MCP_SCOPES.

The stdio process has the permissions of its launching local user. It intentionally
does not expose remote HTTP or human-approval actions. Each tool is scoped to one
project, and IDs are checked against that project before returning content.
"""
import os
from mcp.server.fastmcp import FastMCP
from sqlalchemy import select
from .db import Session, Project, Record, Run, Chunk, Document, RunEvent
from .contracts import RunInput
from .accounts import Ownership, identity
from .sources import search_literature, retrieve, find_resources


mcp = FastMCP('ResearchPilot')


def scope(required):
    project_id = os.environ.get('MCP_PROJECT_ID', '').strip()
    scopes = set(os.environ.get('MCP_SCOPES', 'read,search').split(','))
    if not project_id:
        raise ValueError('Set MCP_PROJECT_ID to explicitly scope this local client.')
    if required not in scopes:
        raise PermissionError(f'This client is not granted the {required} capability.')
    with Session() as db:
        project = db.get(Project, project_id)
        if not project or project.demo:
            raise ValueError('The configured project does not exist.')
        # Only the trusted local operator chooses MCP_PROJECT_ID.
        identity.set(db.scalar(select(Ownership.account_id).where(Ownership.project_id==project_id)))
    return project_id


@mcp.tool()
def project_snapshot() -> dict:
    """Read the evidence, artifacts and investigations in the configured project."""
    project_id = scope('read')
    from .main import project_snapshot as snapshot
    with Session() as db:
        return snapshot(db, project_id)


@mcp.tool()
def literature_search(query: str, limit: int = 8) -> dict:
    """Search scholarly metadata. Results are candidates, not verified findings."""
    scope('search')
    if not 3 <= len(query) <= 500 or not 1 <= limit <= 20:
        raise ValueError('Query must be 3–500 characters and limit must be 1–20.')
    return {'papers': search_literature(query, limit)}


@mcp.tool()
def evidence_search(query: str) -> dict:
    """Retrieve source passages from the configured project using lexical ranking."""
    project_id = scope('read')
    if not 2 <= len(query) <= 1000:
        raise ValueError('Query must be 2–1000 characters.')
    with Session() as db:
        return {'evidence': [{'id': c.id, 'document_id': c.document_id, 'text': c.text, 'page': c.page} for c in retrieve(db, project_id, query)]}


@mcp.tool()
def evidence_read(evidence_id: str) -> dict:
    """Read an exact recorded source span and its document metadata."""
    project_id = scope('read')
    with Session() as db:
        chunk = db.scalar(select(Chunk).where(Chunk.id == evidence_id, Chunk.project_id == project_id))
        if not chunk:
            raise ValueError('Evidence does not belong to the configured project.')
        doc = db.get(Document, chunk.document_id)
        return {'id': chunk.id, 'text': chunk.text, 'page': chunk.page, 'start': chunk.start, 'end': chunk.end, 'document': {'id': doc.id, 'title': doc.title, 'url': doc.url, 'status': doc.status}}


@mcp.tool()
def investigation_start(objective: str) -> dict:
    """Queue a live investigation. Requires explicit run scope; consumes model budget."""
    project_id = scope('run')
    from .main import enqueue_run, serialize
    with Session.begin() as db:
        return serialize(enqueue_run(db, project_id, RunInput(objective=objective)))


@mcp.tool()
def investigation_status(run_id: str) -> dict:
    """Read an investigation and its timeline within the configured project."""
    project_id = scope('read')
    from .main import serialize
    from .handoffs import messages_for_run
    with Session() as db:
        run = db.scalar(select(Run).where(Run.id == run_id, Run.project_id == project_id))
        if not run:
            raise ValueError('Investigation does not belong to the configured project.')
        return {
            'run': serialize(run),
            'events': [serialize(e) for e in db.scalars(select(RunEvent).where(RunEvent.run_id == run_id).order_by(RunEvent.id))],
            'handoffs': messages_for_run(db, run),
        }


@mcp.tool()
def artifact_read(artifact_id: str) -> dict:
    """Read a versioned artifact. Unresolved objections and provenance are preserved."""
    project_id = scope('read')
    from .main import serialize
    with Session() as db:
        row = db.scalar(select(Record).where(Record.id == artifact_id, Record.project_id == project_id))
        if not row or row.kind in {'member','query_vector'}:
            raise ValueError('Artifact does not belong to the configured project.')
        if row.kind == 'handoff':
            from .handoffs import public_message
            return public_message(row)
        return serialize(row)


@mcp.tool()
def resource_search(query: str) -> dict:
    """Find GitHub and Hugging Face resources. Paper associations remain unverified."""
    scope('search')
    if not 3 <= len(query) <= 500:
        raise ValueError('Query must be 3–500 characters.')
    return find_resources(query)


if __name__ == '__main__':
    scope('read')
    mcp.run(transport='stdio')
