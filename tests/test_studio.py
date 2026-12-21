import io
import zipfile

from sqlalchemy import select
from test_api import pdf_bytes, project

from backend import intelligence
from backend.db import Chunk, record
from backend.workflow import corpus_fingerprint


def test_blind_review(api, monkeypatch):
    c, _ = api
    root = "/api/v1/projects/" + project(c)

    def invite(role):
        return c.post(root + "/members", json={"name": role, "role": role}).json()

    def guest(member, data=None):
        return c.post("/api/v1/guest-room", headers={"Authorization": "Bearer " + member["token"]}, json=data)

    a, b = invite("reviewer"), invite("reader")
    task = {"kind": "task", "text": "Check claims"}
    assert guest(a, task).status_code == 403
    assert c.post(root + "/room", json=dict(task, assignee=b["id"])).status_code == 422
    key = c.post(root + "/room", json=task).json()["messages"][0]["id"]
    review = {"kind": "review", "target": key, "text": "Confounding risk"}
    assert guest(b, review).status_code == 403
    assert guest(a, review).is_success
    assert "Confounding risk" not in guest(b).text
    assert "digest" not in c.get(root + "/room").text
    assert c.post(root + "/room", json=dict(review, kind="resolution")).is_success
    assert "Confounding risk" in guest(b).text
    assert guest(a, review).status_code == 409
    assert c.post(root + "/room", json=dict(task, kind="revoke", target=a["id"])).is_success
    assert guest(a).status_code == 403
    from backend.config import settings

    monkeypatch.setattr(settings, "pilot_password", "owner-only")
    assert guest(b).is_success
    assert c.get(root + "/studio", headers={"Authorization": "Bearer " + b["token"]}).status_code == 401


def test_reader_and_monitor(api, monkeypatch):
    c, factory = api
    pid = project(c)
    root = "/api/v1/projects/" + pid
    studio = root + "/studio/"

    def post(action, data):
        return c.post(studio + action, json=data)

    c.post(root + "/documents", files={"file": ("paper.pdf", pdf_bytes(), "application/pdf")})
    with factory.begin() as db:
        chunk = db.scalar(select(Chunk))
        record(db, pid, "claim", {"statement": "Adaptive retrieval is evaluated"})
    assert c.get(studio + "paper/" + chunk.document_id).is_success
    note = {"passage": chunk.id, "start": 0, "quote": "Adaptive retrieval", "note": "Check setting"}
    assert post("annotation", note).json()["body"]["boxes"]
    assert post("annotation", dict(note, start=1)).status_code == 422
    col = {"kind": "collection", "text": "Evidence", "documents": [chunk.document_id]}
    assert c.post(root + "/room", json=col).json()["papers"][0]["id"] == chunk.document_id
    assert c.post("/api/v1/projects/" + project(c) + "/room", json=col).status_code == 422
    draft = {
        "kind": "draft",
        "title": "Study",
        "content": "## Results\nEvidence [" + chunk.id + "]",
        "evidence_ids": [chunk.id],
    }
    key = post("revision", draft).json()["id"]
    assert post("revision", draft).status_code == 409
    assert post("revision", dict(draft, base=key)).is_success
    assert r"\section{Results}" in c.get(studio + "latex/" + key).text
    assert r"\cite{" in c.get(studio + "latex/" + key).text
    assert post("jobs", {"task": "contradictions", "passages": [chunk.id], "prompt": "Compare"}).status_code == 422
    monkeypatch.setattr(
        intelligence, "search_literature", lambda *a, **kw: [{"title": "Adaptive retrieval", "external_id": "W1"}]
    )
    query = {"query": "Adaptive retrieval", "enabled": True}
    assert post("watch", query).is_success
    assert post("scan", query).json()["body"]["coverage"] == 1
    assert not post("scan", query).json()["body"]["papers"]


def test_experiment_and_simulation(api):
    c, factory = api
    pid = project(c)
    studio = "/api/v1/projects/" + pid + "/studio/"

    def post(action, data):
        return c.post(studio + action, json=data)

    assert post("simulate", {}).json()["body"] == post("simulate", {}).json()["body"]
    assert post("simulate", {"observed": [0, 1], "accuracy": 0.5}).json()["body"]["calibration"]["brier"] == 0.25
    assert post("simulate", {"agents": 101}).status_code == 422
    with factory.begin() as db:
        gap = record(db, pid, "gap", {"title": "Method"})
        approval = record(db, pid, "decision", {"artifact_id": gap.id, "action": "approve"})
        passport = record(
            db,
            pid,
            "experiment",
            {"approval_id": approval.id, "gap_id": gap.id, "corpus_fingerprint": corpus_fingerprint(db, pid)},
        )
    dataset = {"values": list(range(20)), "windows": [2, 4], "passport": passport.id}
    assert post("prepare", dict(dataset, windows=[0])).status_code == 422
    plan = post("prepare", dataset).json()
    request = {"trial": plan["id"], "approval": plan["body"]["sha256"], "confirm": True}
    assert post("execute", dict(request, confirm=False)).status_code == 422
    assert post("execute", dict(request, approval="0" * 64)).status_code == 409
    result = post("execute", request).json()
    assert result["body"]["baseline_mae"] == 1
    assert result["body"]["comparisons"][0]["mae"] == 1.5
    assert post("execute", request).json()["id"] == result["id"]
    with zipfile.ZipFile(io.BytesIO(c.get(studio + "package/" + result["id"]).content)) as package:
        assert {"experiment_runner.py", "trial.json", "approval.json", "passport.json", "result.json"} <= set(
            package.namelist()
        )
    another = post("prepare", dict(dataset, windows=[3])).json()
    with factory.begin() as db:
        record(db, pid, "decision", {"artifact_id": gap.id, "action": "reject"})
    assert post("execute", dict(request, trial=another["id"], approval=another["body"]["sha256"])).status_code == 409


def test_semantic_cache_invalidation_and_scoping(api, monkeypatch):
    from backend import models
    from backend.config import settings
    from backend.db import Document

    c, factory = api
    pid = project(c)
    calls = []

    def embed(self, inputs, input_type):
        calls.append(inputs)
        return [[1.0, 0.0]]

    monkeypatch.setattr(models.ModelRouter, "embed", embed)
    with factory.begin() as db:
        db.add(Document(project_id=pid, id="doc", title="Library", fingerprint="f"))
        db.flush()
        db.add_all(
            [
                Chunk(
                    id=str(i),
                    document_id="doc",
                    project_id=pid,
                    text=t,
                    embedding_model=settings.model_embed,
                    embedding=v,
                )
                for i, (t, v) in enumerate([("adaptive retrieval", [0.0, 1.0]), ("candidate method", [1.0, 0.0])])
            ]
        )

    def search(mode):
        return c.post(
            "/api/v1/projects/" + pid + "/studio/search", json={"query": "adaptive retrieval", "strategy": mode}
        ).json()

    assert search("lexical")["items"][0]["id"] == "0"
    assert not calls
    assert search("dense")["items"][0]["id"] == "1"
    assert search("hybrid")["metrics"]["query_cache_hit"]
    with factory.begin() as db:
        db.get(Chunk, "1").embedding = [-1.0, 0.0]
    assert search("dense")["items"][0]["id"] == "0"
    assert len(calls) == 1
