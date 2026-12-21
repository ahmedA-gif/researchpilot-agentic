import shutil

import pymupdf
import pytest
from sqlalchemy import select
from test_api import project

from backend import intelligence
from backend.db import Record
from backend.sources import page_preview


def test_pdf_table_and_file_roundtrip(api):
    client, _ = api
    root = "/api/v1/projects/" + project(client)
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for i in range(3):
            page.draw_line((50, 50 + i * 35), (350, 50 + i * 35))
            page.draw_line((50 + i * 150, 50), (50 + i * 150, 120))
        for i, t in enumerate(["Dataset", "Metric", "Evaluation", "Accuracy"]):
            page.insert_text((60 + (i % 2) * 150, 73 + (i // 2) * 35), t)
        data = pdf.tobytes()
    doc = client.post(root + "/documents", files={"file": ("table.pdf", data, "application/pdf")}).json()
    assert client.get(root + "/documents/" + doc["id"] + "/file").content == data
    path = root + "/studio/paper/" + doc["id"]
    assert client.get(path).json()["tables"] == [[["Dataset", "Metric"], ["Evaluation", "Accuracy"]]]
    assert client.get(path + "?page=2").status_code == 404


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract is optional")
def test_live_ocr_annotation(api):
    c, _ = api
    root = "/api/v1/projects/" + project(c)
    with pymupdf.open() as pdf, pymupdf.open() as scan:
        sheet = pdf.new_page()
        sheet.insert_text((50, 100), "Evidence retrieval requires careful review.", fontsize=19)
        image = sheet.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
        page = scan.new_page()
        page.insert_image(page.rect, stream=image)
        data = scan.tobytes()
    key = c.post(root + "/documents", files={"file": ("scan.pdf", data, "application/pdf")}).json()["id"]
    passage = c.get(root + "/studio/paper/" + key).json()["passages"][0]
    hit = c.post(root + "/studio/search", json={"query": "careful review", "strategy": "lexical"}).json()["items"][0]
    loc = hit["location"]
    preview = c.get(
        root + "/evidence/" + hit["id"] + "/preview", params={"start": loc["start"], "end": loc["end"]}
    ).json()
    assert preview["source"] == "ocr" and preview["boxes"]
    quote = "careful review"
    note = {"passage": passage["id"], "quote": quote, "start": passage["text"].index(quote), "note": "Review"}
    boxes = c.post(root + "/studio/annotation", json=note).json()["body"]["boxes"]
    assert len(boxes) == 1 and 0.07 < boxes[0]["top"] < 0.15


def test_case_variants_do_not_produce_two_highlights(tmp_path):
    path = tmp_path / "duplicates.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((50, 100), "Control group")
        page.insert_text((50, 200), "CONTROL GROUP")
        pdf.save(path)
    assert not page_preview(path, 1, "Control group")["boxes"]


def test_scheduled_monitor_throttles_and_pauses(api, monkeypatch):
    c, factory = api
    root = "/api/v1/projects/" + project(c) + "/studio/"
    monkeypatch.setattr(intelligence, "Session", factory)
    calls = []

    def search(query, **options):
        calls.append(query)
        assert options["newest"]
        return [{"external_id": "p1", "title": "Novel research"}]

    monkeypatch.setattr(intelligence, "search_literature", search)
    config = {"query": "retrieval", "enabled": True}
    assert c.post(root + "watch", json=config).is_success
    intelligence.poll_monitors()
    intelligence.poll_monitors()
    assert calls == ["retrieval"]
    with factory() as db:
        assert db.scalar(select(Record).where(Record.kind == "scan")).body["searched"] == 1
    c.post(root + "watch", json=dict(config, enabled=False))
    intelligence.poll_monitors()
    assert len(calls) == 1


def test_connector_roundtrip_studio_queue_and_mcp_tools(api, monkeypatch):
    from backend import main
    from backend import mcp_server as mcp

    c, factory = api
    assert c.get("/api/v1/auth/session").json()["authenticated"]
    pid = project(c)
    root = "/api/v1/projects/" + pid
    monkeypatch.setattr(mcp, "Session", factory)
    monkeypatch.setenv("MCP_PROJECT_ID", pid)
    monkeypatch.setenv("MCP_SCOPES", "search,read,run")
    paper = {"title": "Retrieval", "external_id": "qa", "abstract": "Adaptive retrieval in a controlled study."}
    resources = {"resources": [{"name": "QA project", "source": "GitHub", "status": "candidate"}], "errors": []}
    for module in [mcp, main]:
        monkeypatch.setattr(module, "search_literature", lambda *args, **kwargs: [paper])
        monkeypatch.setattr(module, "find_resources", lambda q: resources)
    assert c.get(root + "/search?q=adaptive").json()["papers"] == mcp.literature_search("adaptive")["papers"]
    assert c.post(root + "/resources", json={"query": "adaptive"}).json() == mcp.resource_search("adaptive")
    c.post(root + "/documents/import", json=paper).raise_for_status()
    eid = mcp.evidence_search("adaptive")["evidence"][0]["id"]
    assert mcp.evidence_read(eid)["text"] == paper["abstract"]
    resource = mcp.project_snapshot()["resources"][0]
    assert mcp.artifact_read(resource["id"])["body"]["name"] == "QA project"
    member = c.post(root + "/members", json={"name": "Invitee", "role": "reader"}).json()
    with pytest.raises(ValueError):
        mcp.artifact_read(member["id"])
    run = mcp.investigation_start("Evaluate adaptive retrieval methods")
    assert mcp.investigation_status(run["id"])["run"]["status"] == "queued"
    c.post(
        root + "/studio/revision", json={"kind": "profile", "title": "Scope", "content": "Controlled trials"}
    ).raise_for_status()
    assert c.get(root + "/studio").json()[0]["kind"] == "profile"
    resp = c.post(root + "/studio/jobs", json={"task": "reader", "prompt": "Explain evidence", "passages": [eid]})
    assert resp.status_code == 202 and resp.json()["status"] == "queued"


def test_two_column_native_order_and_quote_geometry(tmp_path):
    from backend.sources import reading_order

    path = tmp_path / "columns.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for i, (x, y) in enumerate([(35, 60), (35, 250), (320, 60), (320, 250)]):
            page.insert_textbox(
                (x, y, x + 215, y + 130),
                f"Paragraph {i} in a two column document. The observation belongs to this paragraph and must stay together.",
                fontsize=11,
            )
        pdf.save(path)
        text = reading_order(page)
        assert text.index("Paragraph 1") < text.index("Paragraph 2")
    assert page_preview(path, 1, "Paragraph 1")["boxes"]


def test_search_scopes_papers_and_opens_exact_page(api, monkeypatch):
    from backend import main

    client, _ = api
    root = "/api/v1/projects/" + project(client)
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((50, 60), "The first page only describes sample selection procedures.")
        page = pdf.new_page()
        for i in range(10):
            page.insert_text((50, 60 + i * 20), f"Background material about sampling procedures in cohort {i}.")
        target = "Adding a second retriever increased precision by six points."
        page.insert_text((50, 400), target)
        doc = client.post(
            root + "/documents", files={"file": ("analysis.pdf", pdf.tobytes(), "application/pdf")}
        ).json()
    other = client.post(
        root + "/documents/import",
        json={"title": "Alternative", "external_id": "abc", "abstract": "Precision was unchanged."},
    ).json()

    def search(key, q):
        return client.post(root + "/studio/search", json={"query": q, "strategy": "lexical", "document": key})

    hit = search(doc["id"], "How did a second retriever affect precision?").json()["items"][0]
    assert hit["page"] == 2 and hit["location"]["quote"] == target
    pos = hit["location"]
    assert pos["start"] > 300
    preview = root + "/evidence/" + hit["id"] + "/preview"
    rendered = client.get(preview, params={"start": pos["start"], "end": pos["end"]}).json()
    assert rendered["page"] == 2 and rendered["boxes"][0]["top"] > 0.4
    assert client.get(preview, params={"start": 5, "end": 50000}).status_code == 422
    assert search(doc["id"], "what is a lunar eclipse?").json()["items"] == []
    assert search(other["id"], "precision").json()["items"][0]["page"] == 0
    assert search("invalid", "precision").status_code == 404
    monkeypatch.setattr(
        main,
        "search_literature",
        lambda q: [{"external_id": "remote", "abstract": "Other information. Precision was unchanged."}],
    )
    assert (
        client.get(root + "/search?q=precision").json()["highlights"]["remote"]["quote"] == "Precision was unchanged."
    )
