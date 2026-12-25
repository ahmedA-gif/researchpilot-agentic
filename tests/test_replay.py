from sqlalchemy import select
from test_api import pdf_bytes, project

from backend import frontier
from backend.db import Chunk, record


def test_replay_boundaries(api, monkeypatch):
    c, _ = api
    root = "/api/v1/projects/" + project(c)

    def owner(kind, text="Test shared statement", target=""):
        return c.post(root + "/room", json={"kind": kind, "text": text, "target": target})

    def invite(role):
        return c.post(root + "/members", json={"name": role, "role": role}).json()

    def guest(member, data=None):
        return c.post("/api/v1/guest-room", headers={"Authorization": "Bearer " + member["token"]}, json=data)

    def recap():
        return c.post(root + "/studio/turn", json={"task": "replay", "prompt": "private prompt"}).json()

    reader, reviewer, editor, supervisor = [invite(role) for role in ("reader", "reviewer", "editor", "supervisor")]
    assert guest(reader, {"kind": "hypothesis", "text": "No"}).status_code == 403
    assert guest(editor, {"kind": "decision", "text": "No"}).status_code == 403
    idea = guest(editor, {"kind": "hypothesis", "text": "Stratification may reduce variance."}).json()["messages"][0][
        "id"
    ]
    assert recap()["detail"].startswith("Share at least")
    assert owner("decision", target="forged").status_code == 422
    assert guest(
        supervisor, {"kind": "decision", "text": "Compare against random sampling.", "target": idea}
    ).is_success
    task = owner("task", "Check the baseline").json()["messages"][-1]["id"]
    assert guest(reviewer, {"kind": "review", "target": task, "text": "Sealed comment"}).is_success

    class Model:
        bad = False
        audits = 0

        def __init__(self, rid):
            pass

        def structured(self, instruction, ctx, schema, strong=False):
            assert "Sealed comment" not in str(ctx) and "private prompt" not in str(ctx)
            if strong:
                Model.audits += 1
                return schema(faithful=Model.audits > 1, reason="Private audit")
            return schema(
                title="Trial",
                answer="A private proposal",
                next_step="Compare.",
                event_numbers=[1, 999] if self.bad else [1],
            )

    monkeypatch.setattr(frontier, "ModelRouter", Model)
    draft = recap()
    assert Model.audits == 2 and draft["body"]["citations"][0]["evidence_id"] == idea
    assert len(draft["body"]["citations"]) == 3
    assert "A private proposal" not in guest(reader).text
    assert guest(supervisor, {"kind": "recap", "text": "Approval", "target": draft["id"]}).status_code == 403
    other = "/api/v1/projects/" + project(c)
    assert c.post(other + "/room", json={"kind": "recap", "text": "copy", "target": draft["id"]}).status_code == 404
    assert owner("recap", "Spoof", draft["id"]).is_success
    shared = guest(reader).text
    assert "A private proposal" in shared
    assert all(x not in shared for x in ("Spoof", "private prompt", "Private audit", "Sealed comment"))
    assert owner("recap", target=draft["id"]).status_code == 409
    Model.bad = True
    withheld = recap()
    assert withheld["body"]["status"] == "insufficient"
    assert owner("recap", target=withheld["id"]).status_code == 422
    Model.bad = False
    stale = recap()
    assert owner("resolution", target=task).is_success
    assert "Sealed comment" in guest(reader).text
    assert owner("recap", target=stale["id"]).status_code == 409
    assert owner("revoke", target=reader["id"]).is_success
    assert guest(reader).status_code == 403


def test_share_only_exact_approved_passages(api):
    c, factory = api
    pid = project(c)
    root = "/api/v1/projects/" + pid
    c.post(root + "/documents", files={"file": ("paper.pdf", pdf_bytes(), "application/pdf")})
    with factory.begin() as db:
        chunk = db.scalar(select(Chunk))
        item = {
            "task": "firewall",
            "status": "supported",
            "answer": "Adaptive retrieval was tested.",
            "prompt": "Private input",
            "refs": [{"quote": "Adaptive retrieval", "paper": chunk.document_id, "evidence_id": chunk.id}],
        }
        key = record(db, pid, "session_turn", item).id
        forged = record(db, pid, "session_turn", item | {"status": "insufficient"}).id

    def share(target):
        return c.post(root + "/room", json={"kind": "finding", "text": "Fake text", "target": target})

    assert share(key).status_code == 422
    assert c.post(
        root + "/room", json={"kind": "collection", "text": "Study", "documents": [chunk.document_id]}
    ).is_success
    assert share(forged).status_code == 422
    result = share(key)
    msg = result.json()["messages"][-1]
    assert msg["text"] == item["answer"] and msg["passages"][0]["quote"] == "Adaptive retrieval"
    assert "Private input" not in result.text and chunk.id not in result.text
    with factory.begin() as db:
        db.get(Chunk, chunk.id).text = "Changed"
    assert share(key).status_code == 409
