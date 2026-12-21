"""Research correctness and recovery checks. No provider or scholarly network access."""
import json
import time
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import db, embedding_index, models, worker, workflow
from backend.contracts import Budget, Critique, Extraction, GapSet, InvestigationPlan, Judgment
from backend.db import Chunk, Document, Project, Record, Run, record
from backend.exports import render_artifact
from backend.verification import CoverageAudit, CoverageJudgment


@pytest.fixture
def memory_db(monkeypatch, tmp_path):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    db.Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    for module in [db, embedding_index, models, worker, workflow]:
        monkeypatch.setattr(module, 'Session', factory)
    monkeypatch.setattr(workflow.settings, 'data_dir', tmp_path)
    monkeypatch.setattr(workflow.settings, 'database_url', 'sqlite://')
    with factory.begin() as session:
        session.add(Project(id='project', name='Evidence study'))
        session.flush()
        session.add(Document(id='paper', project_id='project', title='Evaluation study', fingerprint='paper-v1', source='Upload', year=2024))
        session.flush()
        session.add(Chunk(id='passage', project_id='project', document_id='paper', text='Adaptive retrieval improved accuracy on the evaluated dataset. Further experiments are required to generalize this finding.', page=2))
        session.add(Run(id='run', project_id='project', objective='Evaluate adaptive retrieval accuracy and limitations', budget=Budget().model_dump(), status='running', started=time.time()))
    yield factory
    engine.dispose()


def state():
    return {'run_id': 'run', 'project_id': 'project', 'objective': 'Evaluate adaptive retrieval accuracy and limitations', 'queries': ['adaptive retrieval accuracy'], 'evidence_ids': ['passage']}


def test_invalid_dependency_graph_rejected():
    plan = InvestigationPlan(queries=['retrieval'], tasks=[{'id': 'a', 'capability': 'discovery', 'query': 'retrieval', 'depends_on': ['b'], 'success': 'evidence'}, {'id': 'b', 'capability': 'review', 'query': 'retrieval', 'depends_on': ['a'], 'success': 'checked'}])
    assert not workflow.valid_task_dag(plan)


def test_fabricated_quote_never_becomes_claim(memory_db, monkeypatch):
    fake = Mock()
    fake.structured.return_value = Extraction(claims=[{'statement': 'All retrieval systems achieve perfect accuracy.', 'quote': 'All systems achieve perfect accuracy.', 'evidence_id': 'passage', 'category': 'finding'}])
    monkeypatch.setattr(workflow, 'ModelRouter', lambda _: fake)
    result = workflow.extraction_node(state())
    assert result['claim_ids'] == []
    assert fake.structured.call_count == 1
    with memory_db() as session:
        assert not session.scalars(select(Record).where(Record.kind == 'claim')).all()
        assert session.scalar(select(Record).where(Record.kind == 'validation')).body['status'] == 'rejected'


def test_quote_existence_does_not_mean_claim_support(memory_db, monkeypatch):
    fake = Mock()
    fake.structured.side_effect = [
        Extraction(claims=[{'statement': 'Adaptive retrieval always improves accuracy.', 'quote': 'Adaptive retrieval improved accuracy on the evaluated dataset.', 'evidence_id': 'passage', 'category': 'finding'}]),
        CoverageJudgment(parts=[{'part': 'All tasks', 'status': 'missing'}], explanation='The source covers one dataset, not all tasks.'),
    ]
    monkeypatch.setattr(workflow, 'ModelRouter', lambda _: fake)
    result = workflow.extraction_node(state())
    with memory_db() as session:
        assert session.get(Record, result['claim_ids'][0]).body['status'] == 'insufficient'
    # Completed extraction replays from its durable batch, with no model calls.
    assert workflow.extraction_node(state()) == result
    assert fake.structured.call_count == 2


def test_reviewers_do_not_receive_one_anothers_critiques(memory_db, monkeypatch):
    inputs = []

    def review(instruction, context, schema, **kwargs):
        inputs.append(json.loads(json.dumps(context)))
        context['leaked_review'] = 'Must not reach the next critic'
        return Critique(verdict='revise', summary='Insufficient experiments', objections=['Confirm baseline fairness.'])

    fake = Mock()
    fake.structured.side_effect = review
    monkeypatch.setattr(workflow, 'ModelRouter', lambda _: fake)
    result = workflow.review_node(state() | {'claim_ids': [], 'gap_ids': []})
    assert len(result['review_ids']) == 3
    assert len(inputs) == 3
    assert all('leaked_review' not in context and 'reviews' not in context for context in inputs)
    assert inputs[0] == inputs[1] == inputs[2]


def test_claim_queue_once_and_reclaim_expired_lease(memory_db):
    with memory_db.begin() as session:
        run = session.get(Run, 'run')
        run.status = 'queued'
    lease = worker.claim_next()
    assert lease and lease.run_id == 'run'
    assert worker.claim_next() is None
    with memory_db.begin() as session:
        session.get(Run, 'run').lease_until = time.time() - 1
    replacement = worker.claim_next()
    assert replacement and replacement.until != lease.until
    with pytest.raises(workflow.LeaseLost):
        lease.check()
    worker.finish(lease, 'completed')
    with memory_db() as session:
        assert session.get(Run, 'run').status == 'running'


def test_cancellation_is_not_overwritten_by_worker(memory_db):
    with memory_db.begin() as session:
        session.get(Run, 'run').status = 'queued'
    lease = worker.claim_next()
    with memory_db.begin() as session:
        session.get(Run, 'run').status = 'cancelled'
    worker.finish(lease, 'needs_review')
    with memory_db() as session:
        assert session.get(Run, 'run').status == 'cancelled'


def test_budget_blocks_call_before_dispatch(memory_db):
    with memory_db.begin() as session:
        session.get(Run, 'run').usage = {'calls': 60, 'strong_calls': 0, 'tokens': 100}
    with pytest.raises(models.BudgetExceeded):
        models.reserve('run')
    with memory_db() as session:
        assert session.get(Run, 'run').usage['calls'] == 60


def test_changed_corpus_invalidates_experiment_approval(memory_db, monkeypatch):
    with memory_db.begin() as session:
        gap = record(session, 'project', 'gap', {'title': 'Candidate gap', 'claim_ids': []})
        record(session, 'project', 'decision', {'artifact_id': gap.id, 'action': 'approve', 'corpus_fingerprint': 'old-corpus'})
    fake = Mock()
    monkeypatch.setattr(workflow, 'ModelRouter', lambda _: fake)
    with pytest.raises(workflow.EvidenceInsufficient, match='changed after approval'):
        workflow.compile_experiment('project', gap.id, 'run')
    fake.structured.assert_not_called()


class FakeRouter:
    def __init__(self, run_id):
        self.run_id = run_id

    def embed(self, texts, input_type='passage'):
        models.reserve(self.run_id)
        return [[1.0, 0.1, 0.2] for _ in texts]

    def rerank(self, query, chunks):
        return chunks

    def structured(self, instruction, context, schema, strong=False):
        models.reserve(self.run_id, strong)
        if schema is InvestigationPlan:
            return schema(queries=['adaptive retrieval'], tasks=[{'id': 'discover', 'capability': 'discovery', 'query': 'adaptive retrieval', 'depends_on': [], 'success': 'Find source passages'}])
        if schema is Extraction:
            evidence = context['evidence'][0]
            return schema(claims=[{'statement': 'Adaptive retrieval improved accuracy on the evaluated dataset.', 'evidence_id': evidence['evidence_id'], 'quote': 'Adaptive retrieval improved accuracy on the evaluated dataset.', 'category': 'finding'}, {'statement': 'Further experiments are needed before generalizing the finding.', 'evidence_id': evidence['evidence_id'], 'quote': 'Further experiments are required to generalize this finding.', 'category': 'limitation'}])
        if schema is CoverageJudgment:
            source = context['sources'][0]
            return schema(parts=[{'part': context['claim'], 'status': 'supported',
                                  'witnesses': [{'evidence_id': source['evidence_id'], 'quote': source['text']}]}],
                          explanation='Directly stated within the source scope.')
        if schema is CoverageAudit:
            return schema(outcome='complete', explanation='All parts are present.')
        if schema is Judgment:
            return schema(verdict='insufficient', explanation='No decisive evidence establishes novelty.', evidence_ids=[])
        if schema is GapSet:
            return schema(gaps=[{'title': 'Does the result generalize?', 'description': 'Evaluate a second dataset.', 'claim_ids': [context['claims'][0]['id']], 'counter_query': 'adaptive retrieval generalization', 'limitation': 'Small searched corpus.'}])
        if schema is Critique:
            return schema(verdict='revise', summary='More experimental evidence is needed.', objections=['Verify the second dataset and test controls.'])
        raise AssertionError(f'Unexpected schema: {schema}')


def test_complete_graph_and_checkpoint_replay(memory_db, monkeypatch):
    monkeypatch.setattr(workflow, 'ModelRouter', FakeRouter)
    monkeypatch.setattr(workflow, 'search_literature', lambda *args, **kwargs: [])
    result = workflow.execute_run('run')
    assert result['report_id']
    with memory_db() as session:
        report = session.get(Record, result['report_id'])
        assert len(report.body['claim_ids']) == 2
        assert len(report.body['review_ids']) == 3
        assert 'independent' in report.body['markdown'].lower()
        messages = session.scalars(select(Record).where(Record.kind == 'handoff').order_by(Record.created)).all()
        assert [row.body['message']['sender'] for row in messages] == [
            'planner', 'discovery', 'claim_verifier', 'gap_challenger',
            'review_panel', 'report_composer',
        ]
        assert messages[-1].id == result['handoff_head']
        assert messages[-1].body['message']['outputs']['report_id'] == report.id
        for parent, child in zip(messages, messages[1:]):
            assert child.body['message']['previous_id'] == parent.id
            assert child.body['message']['sender'] == parent.body['message']['recipient']
        calls = session.get(Run, 'run').usage['calls']
        count = len(session.scalars(select(Record)).all())
        for format, prefix in [('json', b'{'), ('pdf', b'%PDF'), ('md', b'#'), ('bib', b'@misc')]:
            content, content_type, filename = render_artifact(session, 'project', report.id, format)
            assert content.startswith(prefix)
            assert content_type and filename.endswith(format)
        with pytest.raises(ValueError):
            render_artifact(session, 'another-project', report.id, 'json')
    replay = workflow.execute_run('run')
    assert replay['report_id'] == result['report_id']
    with memory_db() as session:
        assert session.get(Run, 'run').usage['calls'] == calls
        assert len(session.scalars(select(Record)).all()) == count


def test_committed_handoff_replays_without_rerunning_capability(memory_db):
    capability = Mock(return_value={'evidence_ids': ['passage']})
    node = workflow.audited_node('discovery', 'claim_verifier', capability)
    first = node(state())
    assert node(state()) == first
    assert capability.call_count == 1
    with memory_db() as session:
        handoff = session.get(Record, first['handoff_head'])
        assert handoff.body['message']['outputs']['evidence_ids'] == ['passage']
        from backend.handoffs import public_message
        wire=public_message(handoff)['wire']
        assert 'passage' in wire['kqml'] and 'conversation-id' in wire['fipa_acl']


def test_handoff_rejects_cross_project_evidence(memory_db):
    with memory_db.begin() as session:
        session.add(Project(id='foreign', name='Other corpus'))
        session.flush()
        session.add(Document(id='other-paper', project_id='foreign', title='Other paper', fingerprint='other'))
        session.flush()
        session.add(Chunk(id='foreign-evidence', document_id='other-paper', project_id='foreign', text='Another project passage'))
    node = workflow.audited_node('discovery', 'claim_verifier', lambda _: {'evidence_ids': ['foreign-evidence']})
    with pytest.raises(ValueError, match='outside its project'):
        node(state())
    with memory_db() as session:
        assert session.scalar(select(Record).where(Record.kind == 'handoff')) is None


def test_replan_is_bounded_and_preserves_verification_budget(memory_db):
    assert workflow.after_extraction(state() | {'claim_ids': [], 'retrieval_round': 0}) == 'replan'
    assert workflow.after_extraction(state() | {'claim_ids': [], 'retrieval_round': 2}) == 'challenge'
    with memory_db.begin() as session:
        session.get(Run, 'run').usage = {'calls': 50, 'strong_calls': 0, 'tokens': 100}
    assert workflow.after_extraction(state() | {'claim_ids': [], 'retrieval_round': 0}) == 'challenge'


def test_challenge_creates_linked_revision_without_overwriting_original(memory_db, monkeypatch):
    from backend.contracts import Gap
    with memory_db.begin() as session:
        original = record(session, 'project', 'gap', {
            'title': 'Does fixed-budget evaluation exist?',
            'description': 'Compare adaptive retrieval under a matched token budget.',
            'claim_ids': ['prior-claim'],
            'counter_query': 'adaptive retrieval matched token budget',
            'limitation': 'One corpus',
            'status': 'candidate',
        })
        original_id = original.id
    observed = []

    def assess(_, gap):
        assert isinstance(gap, Gap)
        observed.append(gap.counter_query)
        return gap.model_dump() | {'status': 'weakened', 'counter_search': {'status': 'complete'},
                                   'counter_evidence': ['passage']}

    monkeypatch.setattr(workflow, 'assess_gap', assess)
    result = workflow.challenge_revision(state(), original_id)
    assert workflow.challenge_revision(state(), original_id) == result
    assert observed == ['adaptive retrieval matched token budget']
    with memory_db() as session:
        updated = session.get(Record, result['gap_ids'][0])
        assert updated.supersedes == original_id
        assert updated.body['status'] == 'weakened'
        assert session.get(Record, original_id).body['status'] == 'candidate'


def test_targeted_challenge_reviews_new_revision_independently(memory_db, monkeypatch):
    with memory_db.begin() as session:
        claim = record(session, 'project', 'claim', {'statement': 'A fixed-budget observation.', 'status': 'supported'})
        gap = record(session, 'project', 'gap', {
            'title': 'Does evaluation generalize?',
            'description': 'Use a different dataset under a fixed budget.',
            'claim_ids': [claim.id],
            'counter_query': 'fixed budget evaluation',
            'limitation': 'Single dataset.',
        })
        record(session, 'project', 'challenge_request', {'artifact_id': gap.id}, run_id='run')
        prior_id = gap.id
    monkeypatch.setattr(workflow, 'ModelRouter', FakeRouter)
    monkeypatch.setattr(workflow, 'search_literature', lambda *args, **kwargs: [])
    result = workflow.execute_run('run')
    assert workflow.execute_run('run') == result
    with memory_db() as session:
        revision = session.get(Record, result['gap_ids'][0])
        assert revision.supersedes == prior_id
        reviews = session.scalars(select(Record).where(Record.kind == 'review')).all()
        assert {review.body['role'] for review in reviews} == {'evidence', 'methodology', 'reproducibility'}
        assert all(review.body['input_gap_ids'] == [revision.id] for review in reviews)


def test_corpus_index_reuses_committed_embeddings(memory_db):
    router = Mock()
    router.embed.return_value = [[1.0, 0.5]]
    assert embedding_index.fill_index('project', router, 1) == 1
    assert embedding_index.fill_index('project', router, 1) == 0
    assert router.embed.call_count == 1
    with memory_db() as session:
        assert embedding_index.coverage(session, 'project')['indexed'] == 1

@pytest.mark.parametrize('task', ['reader','contradictions','manuscript','novelty','review','impact'])
def test_specialist_replay_and_untrusted_quotes(task,memory_db,monkeypatch):
    from backend import intelligence
    monkeypatch.setattr(intelligence,'Session',memory_db)
    monkeypatch.setattr(intelligence,'search_literature',lambda *a,**kw:[])
    with memory_db.begin() as session:
        job=intelligence.Job(task=task,prompt='Evaluate adaptive retrieval',roles=list(intelligence.ROLES),passages=['passage'])
        request=record(session,'project','studio_request',job.model_dump(),'run')
    proposal=intelligence.Analysis(sections=[
        dict(heading='Result', text='Unproven claim', witnesses=[dict(evidence_id='passage',quote='Fake quotation')]),
        dict(heading='Result', text='Always generalizes',witnesses=[dict(evidence_id='passage',quote='Further experiments are required')])
    ],limitations='Unknown',verdict='direct_conflict')
    seen=[]
    def reason(state,instruction,context,schema,*args,**kwargs):
        if schema is CoverageJudgment:
            return CoverageJudgment(parts=[dict(part='Scope',status='missing')],explanation='Missing')
        seen.append(context)
        return proposal
    monkeypatch.setattr(workflow,'reason',reason)
    first=intelligence.assess(state(),request)
    assert first==intelligence.assess(state(),request)
    assert len(seen)==(8 if task=='review' else 1)
    if task=='review':
        assert all('reviews' not in item for item in seen[:-1])
        assert len(seen[-1]['reviews'])==7
    with memory_db() as session:
        for row in session.scalars(select(Record).where(Record.kind=='analysis')):
            assert row.body['verdict']=='uncertain'
            if task=='manuscript':
                assert not row.body['sections']
                assert len(row.body['withheld']) == 2
            else:
                assert row.body['sections'][0]['witnesses']==[]
                assert row.body['sections'][1]['status']=='located'


def test_100_controlled_lease_interruptions(memory_db):
    capability=Mock(return_value={'evidence_ids':['passage']})
    node=workflow.audited_node('discovery','claim_verifier',capability)
    with memory_db.begin() as session:
        session.get(Run,'run').status='completed'
    for i in range(100):
        key=f'recovery-{i}'
        with memory_db.begin() as session:
            session.add(Run(id=key,project_id='project',objective='Evaluate retrieval',budget=Budget().model_dump(),status='queued'))
        lease=worker.claim_next()
        assert lease.run_id==key
        inputs=state()|{'run_id':key}
        original=node(inputs)
        with memory_db.begin() as session:
            session.get(Run,key).lease_until=time.time()-1
        replacement=worker.claim_next()
        assert replacement.run_id==key
        worker.finish(lease,'failed')
        replacement.check()
        assert node(inputs)==original
        worker.finish(replacement,'completed')
        with memory_db() as session:
            assert session.get(Run,key).status=='completed'
    assert capability.call_count==100


@pytest.mark.parametrize("same_scope", [False, True])
def test_direct_conflict_requires_independent_scope_audit(memory_db,monkeypatch,same_scope):
    from backend import intelligence as intel
    monkeypatch.setattr(intel,'Session',memory_db)
    with memory_db.begin() as session:
        session.add(Document(id='other',project_id='project',fingerprint='two',title='Comparison'))
        session.flush()
        session.add(Chunk(id='second',project_id='project',document_id='other',text='Adaptive retrieval reduced accuracy.'))
        request=record(session,'project','studio_request',dict(task='contradictions',prompt='Compare results',passages=['passage','second']),'run')
    responses=Mock(side_effect=[
        intel.Analysis(sections=[dict(heading='Outcomes',text='Opposite results',witnesses=[
            dict(evidence_id='passage',quote='Adaptive retrieval improved accuracy'),
            dict(evidence_id='second',quote='Adaptive retrieval reduced accuracy')])],
            limitations='Check scope',verdict='direct_conflict'),
        intel.ScopeAudit(same_population_or_dataset=same_scope,comparable_design=True,same_metric_and_comparator=True,
                         incompatible_outcomes=True,explanation='Scope assessment')])
    monkeypatch.setattr(workflow,'reason',responses)
    intel.assess(state(),request)
    with memory_db() as db:
        row=db.scalar(select(Record).where(Record.kind=='analysis'))
        assert row.body['verdict']==('direct_conflict' if same_scope else 'uncertain')
        assert 'sections' not in responses.call_args.args[2]



def test_manuscript_inserts_only_audited_statements(memory_db, monkeypatch):
    from backend import intelligence as intel

    monkeypatch.setattr(intel, "Session", memory_db)
    with memory_db.begin() as session:
        job = intel.Job(task="manuscript", prompt="Adaptive retrieval", passages=["passage"])
        request = record(session, "project", "studio_request", job.model_dump(), "run")
    quote = "Adaptive retrieval improved accuracy on the evaluated dataset."
    claim = {"heading":"Results","text":quote,"witnesses":[{"evidence_id":"passage","quote":quote}]}
    responses = Mock(side_effect=[
        intel.Analysis(sections=[claim, dict(claim,text="Accuracy always improved.")], limitations="One dataset"),
        CoverageJudgment(parts=[{"part":quote,"status":"supported","witnesses":claim["witnesses"]}], explanation="Exact"),
        CoverageAudit(outcome="complete", explanation="Direct evidence"),
        CoverageJudgment(parts=[{"part":"always","status":"missing"}], explanation="Only one dataset"),
    ])
    monkeypatch.setattr(workflow,"reason",responses)
    intel.assess(state(),request)
    with memory_db() as session:
        body = session.scalar(select(Record).where(Record.kind=="analysis")).body
        assert [s["text"] for s in body["sections"]]==[quote]
        assert body["sections"][0]["status"]=="supported"
        assert body["evidence_quotes"]=={"passage":[quote]}
        assert body["withheld"][0]["gate"]=="incomplete_coverage"


@pytest.mark.parametrize("available", [True, False])
def test_reader_image_model_and_explicit_text_fallback(memory_db, monkeypatch, available):
    import httpx
    from backend import intelligence as intel

    monkeypatch.setattr(intel, "Session", memory_db)
    monkeypatch.setattr(models.settings, "model_vision", "test-vision")
    monkeypatch.setattr(intel,"visual_pages",lambda *args:["data:image/jpeg;base64,AAAA"])
    with memory_db.begin() as session:
        request=record(session,"project","studio_request",{"task":"reader","prompt":"Explain figure 2","mode":"Figure and caption","passages":["passage"]},"run")
    calls=[]
    def submit(self,path,payload,strong):
        calls.append(payload["model"])
        if len(calls)==1:
            assert payload["messages"][-1]["content"][1]["type"]=="image_url"
            if not available:
                raise httpx.HTTPStatusError("unavailable",request=httpx.Request("POST","https://example.com"),response=httpx.Response(503))
        else:
            assert isinstance(payload["messages"][-1]["content"],str)
        return {"choices":[{"message":{"content":json.dumps({"sections":[{"heading":"Chart","text":"Review the axis labels"}],"limitations":"Check source."})}}]}
    monkeypatch.setattr(models.ModelRouter,'request',submit)
    intel.assess(state(),request)
    with memory_db() as session:
        body=session.scalar(select(Record).where(Record.kind=="analysis")).body
        assert body["vision_model"]=="test-vision"
        assert body["image_count"]==int(available)
        assert body["vision_error"]==(None if available else "HTTP 503")
        assert calls==(["test-vision"] if available else ["test-vision",models.settings.model_reasoning])
