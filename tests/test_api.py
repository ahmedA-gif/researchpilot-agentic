
import httpx
import pymupdf
import pytest
from sqlalchemy import select

from backend import main
from backend.config import settings
from backend.db import Project, Document, Chunk, Record, Run, RunEvent, record
from backend.contracts import Budget


def project(client, name='A research project'):
    response = client.post('/api/v1/projects', json={'name': name, 'question': 'How does retrieval improve grounding?'})
    assert response.status_code == 201
    return response.json()['id']


def pdf_bytes():
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), 'Adaptive retrieval is evaluated under a fixed budget with independently verified citations.')
        return document.tobytes()


def test_project_and_health_do_not_expose_credentials(api):
    client, _ = api
    assert client.get('/api/v1/projects').json() == []
    pid = project(client)
    snapshot = client.get(f'/api/v1/projects/{pid}/snapshot')
    assert snapshot.status_code == 200
    assert snapshot.json()['project']['name'] == 'A research project'
    for endpoint in ['/api/v1/system/health', '/api/v1/system/models', f'/api/v1/projects/{pid}/snapshot']:
        response = client.get(endpoint)
        assert 'test-provider-key' not in response.text
    assert client.get('/api/v1/not-a-route').status_code == 404


def test_csrf_rejects_cross_origin_and_missing_header(api):
    client, _ = api
    assert client.post('/api/v1/projects', json={'name': 'Blocked'}, headers={'Origin': 'https://attacker.example'}).status_code == 403
    assert client.post('/api/v1/projects', json={'name': 'Blocked'}, headers={'X-Requested-With': ''}).status_code == 403


def test_untrusted_host_is_rejected_before_local_auth(api, monkeypatch):
    client, _ = api
    assert client.get('/api/v1/system/health', headers={'Host': 'attacker.example'}).status_code == 400
    assert client.get('/api/v1/projects', headers={'Host': 'attacker.example'}).status_code == 400
    assert client.get('/api/v1/system/health', headers={'Host': 'localhost:8000'}).status_code == 200
    monkeypatch.setattr(settings, 'app_env', 'production')
    monkeypatch.setattr(settings, 'allowed_origin', 'https://research.example.org')
    assert main.trusted_hosts() == ['research.example.org']


def test_constraints_are_versioned_and_optimistically_locked(api):
    client, factory = api
    pid = project(client)
    endpoint = f'/api/v1/projects/{pid}/constraints'
    assert client.get(endpoint).json()['constraints'] == []
    first = client.put(endpoint, json={'constraints': ['Use public datasets only.'], 'base_revision': None})
    assert first.status_code == 200
    first_id = first.json()['revision']
    second = client.put(endpoint, json={'constraints': ['Use public datasets only.', 'Limit experiments to one GPU.'], 'base_revision': first_id})
    assert second.status_code == 200
    assert second.json()['revision'] != first_id
    assert client.put(endpoint, json={'constraints': ['A stale edit.'], 'base_revision': first_id}).status_code == 409
    assert client.put(endpoint, json={'constraints': ['x' * 501]}).status_code == 422
    assert client.put(endpoint, json={'constraints': ['x'] * 21}).status_code == 422
    assert client.put(endpoint, json={'constraints': [' ']}).status_code == 422
    with factory() as db:
        original = db.get(Record, first_id)
        latest = db.get(Record, second.json()['revision'])
        assert original.body['constraints'] == ['Use public datasets only.']
        assert latest.supersedes == original.id


def test_constraints_change_invalidates_old_gap_approval(api):
    from backend.workflow import corpus_fingerprint
    client, factory = api
    pid = project(client)
    with factory.begin() as db:
        gap = record(db, pid, 'gap', {'title': 'An earlier gap', 'status': 'candidate', 'counter_search': {'status': 'complete'}, 'corpus_fingerprint': corpus_fingerprint(db, pid), 'constraints_revision_id': None})
        aid = gap.id
    client.put(f'/api/v1/projects/{pid}/constraints', json={'constraints': ['Exclude proprietary datasets.']})
    endpoint = f'/api/v1/projects/{pid}/artifacts/{aid}/actions'
    approved = client.post(endpoint, json={'action': 'approve'})
    assert approved.status_code == 409
    assert 'constraints changed' in approved.json()['detail']
    assert client.post(endpoint, json={'action': 'compile'}).status_code == 409


def test_memory_distinguishes_verified_claims_and_user_decisions(api):
    client, factory = api
    pid, other = project(client), project(client, 'Other project')
    with factory.begin() as db:
        supported = record(db, pid, 'claim', {'statement': 'Source-supported finding', 'status': 'supported'})
        record(db, pid, 'claim', {'statement': 'Unverified idea', 'status': 'candidate'})
        record(db, pid, 'lesson', {'lesson': 'An earlier source was unavailable.', 'source': 'observed_failure'})
        record(db, pid, 'decision', {'artifact_id': 'gap-id', 'action': 'approve'})
        record(db, other, 'claim', {'statement': 'Another project finding', 'status': 'supported'})
        supported_id = supported.id
    client.put(f'/api/v1/projects/{pid}/constraints', json={'constraints': ['Use open-access papers.']})
    memory = client.get(f'/api/v1/projects/{pid}/memory').json()
    assert [row['id'] for row in memory['semantic']] == [supported_id]
    assert 'confidence' not in memory['semantic'][0]['body']
    assert len(memory['episodic']) == 1
    assert memory['normative']['constraints']['constraints'] == ['Use open-access papers.']
    assert len(memory['normative']['approvals']) == 1


def test_password_auth_and_logout(api, monkeypatch):
    client, _ = api
    monkeypatch.setattr(settings, 'fixture_access', False)
    credentials={'username':'researcher','password':'a-long-test-passphrase'}
    assert client.get('/api/v1/projects').status_code == 401
    assert client.post('/api/v1/auth/register',json=credentials).status_code==200
    client.post('/api/v1/auth/logout')
    assert client.post('/api/v1/auth/login', json={**credentials,'password':'wrong'}).status_code == 401
    response = client.post('/api/v1/auth/login', json=credentials)
    assert response.status_code == 200
    assert 'httponly' in response.headers['set-cookie'].lower()
    assert client.get('/api/v1/projects').status_code == 200
    assert client.post('/api/v1/auth/logout').status_code == 200
    assert client.get('/api/v1/projects').status_code == 401


def test_pdf_ingestion_deduplication_and_project_boundaries(api):
    client, factory = api
    first, second = project(client), project(client, 'Another research project')
    data = pdf_bytes()
    response = client.post(f'/api/v1/projects/{first}/documents', files={'file': ('research.pdf', data, 'application/pdf')})
    assert response.status_code == 201
    did = response.json()['id']
    duplicate = client.post(f'/api/v1/projects/{first}/documents', files={'file': ('renamed.pdf', data, 'application/pdf')})
    assert duplicate.json()['id'] == did
    with factory() as db:
        chunk = db.scalar(select(Chunk).where(Chunk.document_id == did))
        cid = chunk.id
        artifact = record(db, first, 'claim', {
            'statement': 'A recorded source claim', 'evidence_ids': [cid],
            'quote': 'evaluated under a fixed budget',
        })
        aid = artifact.id
        db.commit()
    evidence = client.get(f'/api/v1/projects/{first}/evidence/{cid}').json()
    assert evidence['page'] == 1 and evidence['document']['id'] == did
    assert client.get(f'/api/v1/projects/{second}/evidence/{cid}').status_code == 404
    assert client.get(f'/api/v1/projects/{second}/documents/{did}/file').status_code == 404
    assert client.get(f'/api/v1/projects/{second}/artifacts/{aid}').status_code == 404
    graph = client.get(f'/api/v1/projects/{first}/graph').json()
    assert graph['edges'][0]['evidence_id'] == cid
    assert client.get(f'/api/v1/projects/{first}/documents/{did}/file').content.startswith(b'%PDF')
    preview_path = f'/api/v1/projects/{first}/evidence/{cid}/preview'
    preview = client.get(preview_path, params={'claim_id': aid}).json()
    assert preview['image'].startswith('data:image/png;base64,')
    assert preview['page'] == 1 and preview['boxes']
    assert all(0 < box['width'] < 1 and 0 < box['height'] < 1 for box in preview['boxes'])
    assert client.get(preview_path).json()['boxes'] == []
    assert client.get(f'/api/v1/projects/{second}/evidence/{cid}/preview').status_code == 404


def test_invalid_document_and_unsafe_source_url(api):
    client, _ = api
    pid = project(client)
    assert client.post(f'/api/v1/projects/{pid}/documents', files={'file': ('x.pdf', b'not a pdf')}).status_code == 422
    assert client.post(f'/api/v1/projects/{pid}/documents/import', json={'external_id': 'x', 'title': 'Unsafe URL', 'url': 'javascript:alert(1)'}).status_code == 422


def test_doi_resolution_then_import_is_deduplicated(api, monkeypatch):
    client, _ = api
    pid = project(client)
    paper = {'external_id': '10.1234/research', 'doi': '10.1234/research', 'url': 'https://doi.org/10.1234/research', 'title': 'Verified bibliographic metadata', 'authors': ['A. Researcher'], 'year': 2025, 'source': 'Crossref', 'abstract': ''}
    monkeypatch.setattr(main, 'resolve_doi', lambda doi: paper)
    response = client.get(f'/api/v1/projects/{pid}/doi', params={'doi': '10.1234/research'})
    assert response.status_code == 200
    imported = client.post(f'/api/v1/projects/{pid}/documents/import', json=response.json()['paper'])
    assert imported.status_code == 201
    assert imported.json()['status'] == 'metadata_only'
    paper['doi'] = 'https://doi.org/10.1234/research'
    duplicate = client.post(f'/api/v1/projects/{pid}/documents/import', json=paper)
    assert duplicate.json()['id'] == imported.json()['id']


def test_approval_is_snapshot_bound_and_duplicate_safe(api):
    from backend.workflow import corpus_fingerprint
    client, factory = api
    pid = project(client)
    with factory.begin() as db:
        gap = record(db, pid, 'gap', {'title': 'A bounded research hypothesis', 'description': 'Test adaptive retrieval', 'status': 'candidate', 'counter_search': {'status': 'complete'}, 'corpus_fingerprint': corpus_fingerprint(db, pid)})
        aid = gap.id
    endpoint = f'/api/v1/projects/{pid}/artifacts/{aid}/actions'
    first = client.post(endpoint, json={'action': 'approve'})
    assert first.status_code == 200
    second = client.post(endpoint, json={'action': 'approve'})
    assert second.status_code == 200
    assert first.json()['decision']['id'] == second.json()['decision']['id']
    assert first.json()['run']['id'] == second.json()['run']['id']
    assert client.post(endpoint, json={'action': 'reject'}).status_code == 200
    assert client.post(endpoint, json={'action': 'compile'}).status_code == 409


def test_queue_idempotency_budget_and_cancel(api):
    client, _ = api
    pid = project(client)
    url = f'/api/v1/projects/{pid}/runs'
    payload = {'objective': 'Investigate reliable citation verification.'}
    first = client.post(url, json=payload, headers={'Idempotency-Key': 'same-request'})
    assert first.status_code == 202
    duplicate = client.post(url, json=payload, headers={'Idempotency-Key': 'same-request'})
    assert duplicate.json()['id'] == first.json()['id']
    assert client.post(url, json={'objective': 'Different question about reliability.'}, headers={'Idempotency-Key': 'same-request'}).status_code == 409
    assert client.post(url, json={'objective': 'Investigate citations.', 'budget': {'max_calls': 10000}}).status_code == 422
    assert client.post(url, json=payload).status_code == 202
    assert client.post(url, json=payload).status_code == 202
    assert client.post(url, json=payload).status_code == 429
    rid = first.json()['id']
    assert client.post(f'/api/v1/runs/{rid}/actions', json={'action': 'cancel'}).json()['status'] == 'cancelled'
    assert client.post(f'/api/v1/runs/{rid}/actions', json={'action': 'resume'}).status_code == 409


def test_run_requires_live_project_and_provider(api, monkeypatch):
    client, factory = api
    pid = project(client)
    monkeypatch.setattr(settings, 'nvidia_api_key', '')
    assert client.post(f'/api/v1/projects/{pid}/runs', json={'objective': 'Investigate reliable research.'}).status_code == 503
    monkeypatch.setattr(settings, 'nvidia_api_key', 'test-provider-key')
    with factory.begin() as db:
        db.get(Project, pid).demo = True
    assert client.post(f'/api/v1/projects/{pid}/runs', json={'objective': 'Investigate reliable research.'}).status_code == 404
    assert client.get('/api/v1/projects').json() == []
    assert client.get(f'/api/v1/projects/{pid}/snapshot').status_code == 404


def test_event_reconnect_uses_persisted_cursor(api):
    client, factory = api
    pid = project(client)
    with factory.begin() as db:
        run = Run(project_id=pid, objective='A completed investigation', status='completed', budget=Budget().model_dump())
        db.add(run)
        db.flush()
        first = RunEvent(run_id=run.id, kind='plan', message='First event')
        second = RunEvent(run_id=run.id, kind='compose', message='Second event')
        db.add_all([first, second])
        db.flush()
        rid, cursor = run.id, first.id
    response = client.get(f'/api/v1/runs/{rid}/events', headers={'Last-Event-ID': str(cursor)})
    assert 'First event' not in response.text
    assert 'Second event' in response.text
    assert 'event: complete' in response.text
    assert client.get(f'/api/v1/runs/{rid}/events', headers={'Last-Event-ID': 'bad'}).status_code == 422


def test_stale_gap_cannot_be_approved(api):
    client, factory = api
    pid = project(client)
    with factory.begin() as db:
        gap = record(db, pid, 'gap', {'title': 'A candidate gap', 'counter_search': {'status': 'complete'}, 'corpus_fingerprint': 'old'})
        aid = gap.id
        record(db, pid, 'update', {'affected_ids': [aid], 'status': 'needs_revalidation'})
    response = client.post(f'/api/v1/projects/{pid}/artifacts/{aid}/actions', json={'action': 'approve'})
    assert response.status_code == 409
    with factory() as db:
        assert db.scalar(select(Record).where(Record.kind == 'decision')) is None


def test_provider_failure_is_actionable(api, monkeypatch):
    client, _ = api
    pid = project(client)
    def unavailable(*args):
        raise httpx.ConnectError('provider unavailable')
    monkeypatch.setattr(main, 'search_literature', unavailable)
    response = client.get(f'/api/v1/projects/{pid}/search', params={'q': 'reliable retrieval'})
    assert response.status_code == 502
    assert 'upload a PDF' in response.json()['detail']


def test_mcp_project_scope_rejects_cross_project_evidence(api, monkeypatch):
    from backend import mcp_server
    client, factory = api
    first, second = project(client), project(client, 'Second project')
    monkeypatch.setattr(mcp_server, 'Session', factory)
    monkeypatch.setenv('MCP_PROJECT_ID', first)
    monkeypatch.setenv('MCP_SCOPES', 'read')
    with factory.begin() as db:
        doc = Document(project_id=second, title='Private to another project', fingerprint='unique')
        db.add(doc)
        db.flush()
        chunk = Chunk(project_id=second, document_id=doc.id, text='A source passage that belongs to a different project.')
        db.add(chunk)
        db.flush()
        cid = chunk.id
    with pytest.raises(ValueError, match='configured project'):
        mcp_server.evidence_read(cid)
    with pytest.raises(PermissionError):
        mcp_server.literature_search('retrieval quality')


def test_handoff_api_exposes_only_public_message(api):
    client, factory = api
    pid = project(client)
    created = client.post(f'/api/v1/projects/{pid}/runs', json={'objective': 'Compare two methods on a public corpus.'})
    assert created.status_code == 202
    rid = created.json()['id']
    assert client.get(f'/api/v1/runs/{rid}/handoffs').json() == []
    from backend.handoffs import Handoff, References, persist
    with factory.begin() as session:
        item = persist(session, pid, rid, 'plan:0', Handoff(
            sender='planner', recipient='discovery', inputs=References(),
            outputs=References(), query_count=1,
        ), {'queries': ['private query']})
        handoff_id = item.id
    response = client.get(f'/api/v1/runs/{rid}/handoffs')
    assert response.status_code == 200
    assert response.json()[0]['id'] == handoff_id
    assert response.json()[0]['recipient'] == 'discovery'
    assert 'private query' not in response.text
    assert client.get('/api/v1/runs/missing/handoffs').status_code == 404


def test_scanned_pdf_uses_saved_ocr_for_highlight(api, monkeypatch):
    from backend import sources
    from backend.ocr import parse_words
    client, factory = api
    pid = project(client)
    header = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext'
    sentence = 'Adaptive retrieval improved measured accuracy'
    tsv = header + '\n' + '\n'.join(
        f'5\t1\t1\t1\t1\t{i+1}\t{i*100+30}\t40\t84\t30\t96\t{word}'
        for i, word in enumerate(sentence.split())
    )
    words = parse_words(tsv, 650, 1000)
    monkeypatch.setattr(sources, 'scan_page', lambda page: words)
    with pymupdf.open() as pdf:
        pdf.new_page()
        upload = client.post(f'/api/v1/projects/{pid}/documents',
                             files={'file': ('scan.pdf', pdf.tobytes(), 'application/pdf')})
    assert upload.status_code == 201
    did = upload.json()['id']
    with factory.begin() as db:
        chunk = db.scalar(select(Chunk).where(Chunk.document_id == did))
        claim = record(db, pid, 'claim', {'statement': sentence, 'quote': 'improved measured accuracy',
                                         'evidence_ids': [chunk.id]})
        cid, aid = chunk.id, claim.id
    monkeypatch.setattr(sources, 'scan_page', lambda page: pytest.fail('Preview should reuse stored OCR geometry'))
    preview = client.get(f'/api/v1/projects/{pid}/evidence/{cid}/preview', params={'claim_id': aid})
    assert preview.status_code == 200
    result = preview.json()
    assert result['source'] == 'ocr'
    assert len(result['boxes']) == 1
    assert result['boxes'][0]['left'] == pytest.approx(230 / 650)
