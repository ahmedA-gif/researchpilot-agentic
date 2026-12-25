"""Project-scoped collaboration. Only explicitly shared materials leave the owner workspace."""

import hashlib
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import Field
from sqlalchemy import select

from .contracts import Contract
from .db import Document, Record, record

router = APIRouter()
ROLES = Literal["reader", "reviewer", "editor", "supervisor"]


class Member(Contract):
    name: str = Field(min_length=1, max_length=80)
    role: ROLES


class Message(Contract):
    kind: Literal[
        "comment",
        "review",
        "suggestion",
        "task",
        "resolution",
        "collection",
        "revoke",
        "milestone",
        "revision",
        "feedback",
        "complete",
        "hypothesis",
        "finding",
        "recap",
        "decision",
    ]
    text: str = Field(min_length=1, max_length=12000)
    target: str = Field(default="", max_length=100)
    due: str = Field(default="", max_length=10)
    documents: list[str] = Field(default_factory=list, max_length=100)
    assignee: str = Field(default="", max_length=100)


def member_rows(db, pid):
    return list(db.scalars(select(Record).where(Record.project_id == pid, Record.kind == "member")))


def activity(db, pid):
    return list(
        db.scalars(
            select(Record).where(Record.project_id == pid, Record.kind == "room").order_by(Record.created, Record.id)
        )
    )


def snapshot(db, pid, actor="owner"):
    from .main import project_or_404

    # Guest identity is resolved exclusively by the bearer-token route.
    if actor == "owner":
        project = project_or_404(db, pid)
    else:
        from .db import Project

        project = db.get(Project, pid)
        if not project or project.demo:
            raise HTTPException(404, "Project not found.")
    entries = activity(db, pid)
    revoked = {r.body["target"] for r in entries if r.body["kind"] == "revoke"}
    members = [
        {"id": row.id, "name": row.body["name"], "role": row.body["role"]}
        for row in member_rows(db, pid)
        if row.id not in revoked and row.body["expires"] > time.time()
    ]
    role = next((m["role"] for m in members if m["id"] == actor), "owner" if actor == "owner" else None)
    if not role:
        raise HTTPException(403, "This invitation has expired or been revoked.")
    shared = {key for row in entries if row.body["kind"] == "collection" for key in row.body["documents"]}
    papers = [
        {"id": d.id, "title": d.title, "url": d.url, "year": d.year}
        for d in db.scalars(select(Document).where(Document.project_id == pid, Document.id.in_(shared)))
    ]
    resolved = {r.body["target"] for r in entries if r.body["kind"] == "resolution"}
    messages = [
        {"id": row.id, "created": row.created, **row.body}
        for row in entries
        if actor == "owner"
        or row.body["kind"] != "review"
        or row.body["actor"] == actor
        or row.body["target"] in resolved
    ]
    return {
        "project": project.name,
        "role": role,
        "actor": actor,
        "members": members,
        "papers": papers,
        "messages": messages,
    }


def send(db, pid, actor, message):
    from .main import lock_admission

    lock_admission(db)
    room = snapshot(db, pid, actor)
    allowed = {
        "reader": set(),
        "reviewer": {"comment", "review"},
        "editor": {"comment", "review", "suggestion", "revision", "hypothesis"},
        "supervisor": {
            "comment",
            "review",
            "suggestion",
            "task",
            "milestone",
            "feedback",
            "complete",
            "hypothesis",
            "decision",
        },
    }
    if actor != "owner" and message.kind not in allowed[room["role"]]:
        raise HTTPException(403, "Your project role does not allow this action.")
    members = {m["id"] for m in room["members"]}
    tasks = {r["id"]: r for r in room["messages"] if r["kind"] == "task"}
    if message.kind == "milestone":
        from datetime import date

        try:
            date.fromisoformat(message.due)
        except ValueError:
            raise HTTPException(422, "Choose a milestone deadline.") from None
        if message.assignee and message.assignee not in {m["id"] for m in room["members"] if m["role"] == "editor"}:
            raise HTTPException(422, "Select an active student editor.")
    if message.kind in {"revision", "feedback", "complete"}:
        target = next((m for m in room["messages"] if m["kind"] == "milestone" and m["id"] == message.target), None)
        events = [m for m in room["messages"] if m["target"] == message.target]
        if not target or any(m["kind"] == "complete" for m in events):
            raise HTTPException(409, "Select an open milestone.")
        if message.kind == "revision" and actor != "owner" and target["assignee"] != actor:
            raise HTTPException(403, "This milestone belongs to another researcher.")
        if message.kind == "complete" and not any(m["kind"] == "revision" for m in events):
            raise HTTPException(409, "Submit a revision before completion.")
    if message.kind == "collection":
        found = set(
            db.scalars(select(Document.id).where(Document.project_id == pid, Document.id.in_(message.documents)))
        )
        if not found or found != set(message.documents):
            raise HTTPException(422, "Select papers from this project.")
    if message.kind == "revoke" and message.target not in members:
        raise HTTPException(404, "Member unavailable.")
    eligible = {m["id"] for m in room["members"] if m["role"] != "reader" and m["id"] != actor}
    if message.kind == "task" and message.assignee and message.assignee not in eligible:
        raise HTTPException(422, "Select another member with review access.")
    if message.kind in {"review", "resolution"}:
        task = tasks.get(message.target)
        if not task or any(r["kind"] == "resolution" and r["target"] == message.target for r in room["messages"]):
            raise HTTPException(409, "Select an open review request.")
        if message.kind == "review" and any(
            r["kind"] == "review" and r["actor"] == actor and r["target"] == message.target for r in room["messages"]
        ):
            raise HTTPException(409, "A review has already been submitted for this request.")
        if message.kind == "review" and (task["actor"] == actor or task["assignee"] not in ("", actor)):
            raise HTTPException(403, "Independent review requires an eligible reviewer.")
    body = message.model_dump() | {"actor": actor}
    if message.kind != "collection":
        body["documents"] = []
    if message.kind in ("recap", "finding"):
        from .replay import publish

        body.update(publish(db, pid, room, message))
        body["target"] = ""
    if (
        message.kind in ("decision", "hypothesis")
        and message.target
        and not any(
            e["id"] == message.target and e["kind"] in ("hypothesis", "finding", "decision") for e in room["messages"]
        )
    ):
        raise HTTPException(422, "Select a shared hypothesis, finding or decision.")
    record(db, pid, "room", body)
    return snapshot(db, pid, actor)


@router.post("/api/v1/projects/{pid}/members")
def invite(pid: str, member: Member):
    from .main import Session, project_or_404

    token = secrets.token_urlsafe(32)
    with Session.begin() as db:
        project_or_404(db, pid)
        row = record(
            db,
            pid,
            "member",
            member.model_dump()
            | {"digest": hashlib.sha256(token.encode()).hexdigest(), "expires": time.time() + 30 * 86400},
        )
        return {"id": row.id, "token": token}


@router.get("/api/v1/projects/{pid}/room")
def owner_room(pid: str):
    from .main import Session

    with Session() as db:
        return snapshot(db, pid)


@router.post("/api/v1/projects/{pid}/room")
def owner_send(pid: str, message: Message):
    from .main import Session

    with Session.begin() as db:
        return send(db, pid, "owner", message)


@router.post("/api/v1/guest-room")
def guest(message: Message | None = None, authorization: str = Header(default="")):
    from .main import Session

    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Open a valid room invitation.")
    digest = hashlib.sha256(authorization[7:].encode()).hexdigest()
    with Session.begin() as db:
        member = db.scalar(select(Record).where(Record.kind == "member", Record.body["digest"].as_string() == digest))
        if not member:
            raise HTTPException(403, "Invalid invitation.")
        if message:
            return send(db, member.project_id, member.id, message)
        return snapshot(db, member.project_id, member.id)
