"""Versioned, inspectable messages between bound research capabilities."""

from __future__ import annotations

import json
from typing import Literal

from pydantic import Field
from sqlalchemy import select

from .contracts import Contract
from .db import Chunk, Record, emit, record

Agent = Literal[
    "planner",
    "discovery",
    "claim_verifier",
    "replanner",
    "gap_challenger",
    "review_panel",
    "report_composer",
    "experiment_compiler",
    "researcher",
    "novelty",
    "contradictions",
    "reader",
    "manuscript",
    "review",
    "impact",
]


class References(Contract):
    evidence_ids: list[str] = Field(default_factory=list)
    claim_ids: list[str] = Field(default_factory=list)
    gap_ids: list[str] = Field(default_factory=list)
    review_ids: list[str] = Field(default_factory=list)
    report_id: str | None = None
    experiment_id: str | None = None


class Handoff(Contract):
    version: Literal[1] = 1
    sender: Agent
    recipient: Agent
    previous_id: str | None = None
    retrieval_round: int = Field(default=0, ge=0, le=2)
    inputs: References
    outputs: References
    query_count: int = Field(default=0, ge=0, le=3)
    constraints_revision_id: str | None = None


def references(update: dict) -> References:
    return References.model_validate({key: update[key] for key in References.model_fields if key in update})


def _validate_scope(db, project_id: str, refs: References):
    evidence_ids = set(refs.evidence_ids)
    if evidence_ids:
        found = set(
            db.scalars(
                select(Chunk.id).where(
                    Chunk.project_id == project_id,
                    Chunk.id.in_(evidence_ids),
                )
            )
        )
        if found != evidence_ids:
            raise ValueError("Handoff includes evidence outside its project.")
    expected = {
        "claim": refs.claim_ids,
        "gap": refs.gap_ids,
        "review": refs.review_ids,
        "report": [refs.report_id] if refs.report_id else [],
        "experiment": [refs.experiment_id] if refs.experiment_id else [],
    }
    for kind, ids in expected.items():
        if ids and set(
            db.scalars(
                select(Record.id).where(
                    Record.project_id == project_id,
                    Record.kind == kind,
                    Record.id.in_(ids),
                )
            )
        ) != set(ids):
            raise ValueError(f"Handoff references unavailable {kind} artifacts.")


def persist(db, project_id: str, run_id: str, key: str, handoff: Handoff, update: dict):
    _validate_scope(db, project_id, handoff.inputs)
    _validate_scope(db, project_id, handoff.outputs)
    if handoff.previous_id:
        parent = db.get(Record, handoff.previous_id)
        if not parent or parent.project_id != project_id or parent.run_id != run_id or parent.kind != "handoff":
            raise ValueError("Handoff parent belongs to a different run.")
        if parent.body["message"]["recipient"] != handoff.sender:
            raise ValueError("Handoff does not follow the controller route.")
    row = record(
        db,
        project_id,
        "handoff",
        {
            "message": handoff.model_dump(),
            "checkpoint_update": update,
        },
        run_id,
        key=key,
    )
    emit(
        db,
        run_id,
        "handoff",
        "Agent handoff recorded",
        {
            "handoff_id": row.id,
            "sender": handoff.sender,
            "recipient": handoff.recipient,
        },
    )
    return row


def public_message(row: Record) -> dict:
    message = row.body["message"]
    performative = "inform" if message["recipient"] == "researcher" else "request"
    content = json.dumps(json.dumps(message["outputs"], separators=(",", ":")))

    def envelope(protocol):
        fipa = protocol == "fipa_acl"
        action = performative if fipa else ("tell" if performative == "inform" else "achieve")
        receiver = f"(set (agent-identifier :name {message['recipient']}))" if fipa else message["recipient"]
        sender = f"(agent-identifier :name {message['sender']})" if fipa else message["sender"]
        conversation = f' :conversation-id "{row.run_id}"' if fipa else ""
        reply = f' :in-reply-to "{message["previous_id"]}"' if message.get("previous_id") else ""
        return (
            f'({action} :sender {sender} :receiver {receiver}{conversation} :reply-with "{row.id}"{reply}'
            f" :ontology researchpilot.evidence.v1 :language json :content {content})"
        )

    return {
        "id": row.id,
        "created": row.created,
        **message,
        "wire": {name: envelope(name) for name in ("fipa_acl", "kqml")},
        "performative": performative,
        "conversation_id": row.run_id,
        "in_reply_to": message.get("previous_id"),
        "ontology": "researchpilot.evidence.v1",
    }


def messages_for_run(db, run) -> list[dict]:
    rows = db.scalars(
        select(Record)
        .where(
            Record.project_id == run.project_id,
            Record.run_id == run.id,
            Record.kind == "handoff",
        )
        .order_by(Record.created, Record.id)
    )
    return [public_message(row) for row in rows]
