"""Exercise the full HTTP → worker → checkpoint → approval workflow on a fresh database."""

import io
import os
import zipfile

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from test_api import project
from test_workflow import FakeRouter

from backend import db, embedding_index, intelligence, main, models, worker, workflow
from backend.contracts import Experiment


class Router(FakeRouter):
    def structured(self, instruction, context, schema, strong=False, **kwargs):
        if schema is Experiment:
            return Experiment(
                hypothesis="Test generalization",
                datasets=["second dataset"],
                baselines=["previous value"],
                metrics=["MAE"],
                protocol=["chronological split"],
                compute="CPU",
                unresolved=["licence"],
            )
        return super().structured(instruction, context, schema, strong)


def test_investigation_to_approved_execution(api, monkeypatch, tmp_path):
    c, _ = api
    url = os.getenv("RP_DISPOSABLE_TEST_URL", f"sqlite:///{tmp_path}/journey.db")
    engine = create_engine(url)
    if not os.getenv("RP_DISPOSABLE_TEST_URL"):
        db.Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    for module in [db, main, models, worker, workflow, embedding_index, intelligence]:
        monkeypatch.setattr(module, "Session", factory)
    monkeypatch.setattr(workflow.settings, "database_url", url)
    monkeypatch.setattr(workflow, "ModelRouter", Router)
    monkeypatch.setattr(workflow, "search_literature", lambda *a, **kw: [])
    pid = project(c)
    root = "/api/v1/projects/" + pid

    def post(path, **body):
        resp = c.post(root + path, json=body)
        assert resp.is_success, resp.text[:500]
        return resp.json()

    def process(run):
        lease = worker.claim_next()
        assert lease and lease.run_id == run["id"]
        worker.process(lease)
        link = "/api/v1/runs/" + run["id"]
        row = c.get(link).json()
        assert row["status"] == "needs_review", row["error"]
        assert c.get(link + "/timeline").json()
        assert c.get(link + "/handoffs").json()[-1]["recipient"] == "researcher"

    post("/studio/revision", kind="profile", title="Methods", content="Use CPU only")
    post(
        "/documents/import",
        title="Study",
        external_id="test1",
        abstract="Adaptive retrieval improved accuracy on the evaluated dataset. Further experiments are required to generalize this finding.",
    )
    run = post("/runs", objective="Evaluate adaptive retrieval accuracy and limitations")
    process(run)
    snapshot = c.get(root + "/snapshot").json()
    report = snapshot["reports"][0]
    assert len(report["body"]["claim_ids"]) == 2
    assert workflow.execute_run(run["id"])["report_id"] == report["id"]
    for fmt, prefix in [("pdf", b"%PDF"), ("md", b"#"), ("bib", b"@misc"), ("json", b"{")]:
        assert c.get(root + "/artifacts/" + report["id"] + "?format=" + fmt).content.startswith(prefix)
    assert c.get(root + "/embedding-index").json()["indexed"] == 1
    assert c.get(root + "/retrieve?q=adaptive").json()["evidence"]
    assert {"motivates", "supported"} <= {e["relation"] for e in c.get(root + "/graph").json()["edges"]}
    assert post("/studio/search", strategy="lexical", query="adaptive")["items"]
    gap = snapshot["gaps"][0]
    approved = post("/artifacts/" + gap["id"] + "/actions", action="approve")
    process(approved["run"])
    passport = c.get(root + "/snapshot").json()["experiments"][0]
    plan = post("/studio/prepare", passport=passport["id"], values=list(range(20)), windows=[2, 5])
    result = post("/studio/execute", trial=plan["id"], approval=plan["body"]["sha256"], confirm=True)
    package = c.get(root + "/studio/package/" + result["id"])
    assert zipfile.ZipFile(io.BytesIO(package.content)).testzip() is None
    post("/documents/import", title="New evidence", external_id="test2", abstract="Different population")
    assert c.get(root + "/updates").json()
    assert post("/updates")["status"] == "queued"
    engine.dispose()
