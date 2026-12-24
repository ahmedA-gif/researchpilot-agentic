from test_api import project

from backend import frontier as f
from backend.db import record

quote = "Stratified sampling achieved 82% recall."


def test_studio_turns(api, monkeypatch):
    c, factory = api
    pid = project(c)
    root = "/api/v1/projects/" + pid
    docs = []
    for i in range(2):
        resp = c.post(
            root + "/documents/import",
            json={
                "title": f"Sampling trial {i}",
                "authors": ["A Researcher"],
                "year": 2020 + i,
                "external_id": f"trial-{i}",
                "abstract": quote + " A controlled trial used a held out sample of 100 documents.",
                "source": "OpenAlex",
                "url": "https://example.org/trial",
            },
        )
        docs.append(resp.json()["id"])

    class Router:
        bogus = False

        def __init__(self, rid):
            pass

        def structured(self, instruction, ctx, schema, strong=False):
            w = [
                {
                    "evidence_id": s["evidence_id"],
                    "quote": "Fabricated statement about scores." if self.bogus else quote,
                }
                for s in ctx.get("sources", [])
            ]
            if schema == f.Answer:
                return schema(title="Sampling design", answer=quote, next_step="Which baseline?", witnesses=w)
            if schema == f.Scope:
                return schema(compatible=False, opposite=True, reason="Different scope.")
            if schema.__name__ == "CoverageJudgment":
                return schema(parts=[{"part": quote, "status": "supported", "witnesses": w}], explanation="Matches")
            assert strong
            return schema(outcome="complete", explanation="Complete support")

    monkeypatch.setattr(f, "ModelRouter", Router)
    monkeypatch.setattr(f, "dataset_candidates", lambda t: ([{"name": "fixture"}], True))

    def turn(task, **kwargs):
        return c.post(root + "/studio/turn", json={"task": task, "prompt": quote, "document": docs[0]} | kwargs)

    assert turn("twin").status_code == 422
    assert turn("timeline", compare=docs[0]).status_code == 422
    rows = {}
    for task, status in {
        "copilot": "located",
        "defense": "located",
        "twin": "suggestion",
        "timeline": "scope_review",
        "radar": "located",
        "detective": "located",
        "firewall": "supported",
        "deck": "supported",
    }.items():
        r = turn(task, consent=True, compare=docs[1])
        assert r.is_success, r.text
        rows[task] = r.json()
        assert r.json()["body"]["status"] == status
    assert turn("radar", dataset_query="recall").json()["body"]["datasets"] == [{"name": "fixture"}]
    assert not rows["radar"]["body"]["datasets"]
    numbered = turn("firewall", prompt="Results were strong [1].").json()["body"]
    assert numbered["status"] == "insufficient" and "Numbered" in numbered["audit"]
    linked = rows["deck"]["body"]["refs"][0]["evidence_id"]
    assert turn("firewall", prompt=f"Recall improved [{linked}].", document=docs[1]).status_code == 422
    parent = rows["defense"]["id"]
    assert turn("defense", parent=parent).is_success
    assert turn("copilot", parent=parent).status_code == 409
    assert turn("copilot", parent=rows["copilot"]["id"], document=docs[1]).status_code == 409
    assert len(rows["timeline"]["body"]["refs"]) == 2

    def deck(key, base=None):
        return c.post(
            root + "/studio/deck",
            json={"base": base, "title": "Trial", "slides": [{"source": key, "heading": "Recall"}]},
        )

    assert deck(parent).status_code == 422
    source = rows["deck"]["id"]
    saved = deck(source).json()["id"]
    assert deck(source).status_code == 409
    assert deck(rows["firewall"]["id"], saved).is_success
    Router.bogus = True
    for task in ["copilot", "deck", "firewall"]:
        outcome = turn(task).json()["body"]
        assert outcome["status"] == "insufficient" and not outcome["refs"]
    with factory.begin() as db:
        scan = record(db, pid, "scan", {"papers": [{"external_id": "trial"}]}).id
    for choice in ("saved", "dismissed", "unread"):
        assert c.post(root + "/studio/triage", json={"scan": scan, "paper": "trial", "choice": choice}).is_success
    assert (
        c.post(root + "/studio/triage", json={"scan": scan, "paper": "unknown", "choice": "saved"}).status_code == 404
    )


def test_milestone_permissions(api):
    c, _ = api
    root = "/api/v1/projects/" + project(c)

    def invite(name, role="editor"):
        return c.post(root + "/members", json={"name": name, "role": role}).json()

    student, peer, supervisor = invite("First"), invite("Second"), invite("Teacher", "supervisor")

    def guest(member, kind, target="", **kwargs):
        return c.post(
            "/api/v1/guest-room",
            headers={"Authorization": "Bearer " + member["token"]},
            json=dict(kind=kind, text="Methods review", target=target, **kwargs),
        )

    assert guest(supervisor, "milestone", due="invalid").status_code == 422
    item = guest(supervisor, "milestone", due="2030-02-03", assignee=student["id"]).json()["messages"][0]["id"]
    assert guest(supervisor, "complete", item).status_code == 409
    assert guest(peer, "revision", item).status_code == 403
    assert guest(student, "revision", item).is_success
    assert guest(supervisor, "feedback", item).is_success
    assert guest(student, "complete", item).status_code == 403
    assert guest(supervisor, "complete", item).is_success
    assert guest(student, "revision", item).status_code == 409
