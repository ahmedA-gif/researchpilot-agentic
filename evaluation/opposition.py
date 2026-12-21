"""Compare the unchanged verifier with an opt-in independent contradiction check."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import time

from .scifact import LABELS, SHA256, read_release


def run(archive, prior, per_label, prior_only=False):
    from backend.config import settings
    from backend.contracts import Budget
    from backend.db import Project, Run, Session, init_db
    from backend.models import ModelRouter
    from backend.verification import normalize, verify_sources

    corpus, claims = read_release(archive)
    docs = {str(doc['doc_id']): doc['abstract'] for doc in corpus}
    reports = [json.loads(path.read_text()) for path in prior]
    excluded = {row['claim_id'] for report in reports for row in
                report.get('trials', []) + report.get('verification', {}).get('predictions', [])}
    disagreements = {row['claim_id']: row['ranked_ids'] for report in reports for row in report.get('trials', [])
                     if row['claim_id'] in {212, 1359} and row.get('ranked_ids')}
    pools = {label: [] for label in (*LABELS.values(), 'insufficient')}
    for case in claims:
        if case['id'] in excluded:
            continue
        gold = case['evidence']
        labels = {LABELS[judgment['label']] for annotations in gold.values() for judgment in annotations}
        if len(labels) > 1:
            continue
        labeled_source = next(iter(sorted(gold)), None)
        doc_id = labeled_source or next((str(doc) for doc in case['cited_doc_ids'] if str(doc) in docs), None)
        if doc_id:
            pools[next(iter(labels), 'insufficient')].append((case, doc_id))
    rng = random.Random(20261205)
    selected = [] if prior_only else [('held_out', case, [doc]) for pool in pools.values()
                                      for case, doc in rng.sample(pool, min(per_label, len(pool)))]
    selected += [('prior_disagreement', case, disagreements[case['id']]) for case in claims if case['id'] in disagreements]

    init_db()
    with Session.begin() as db:
        project = Project(name='Opposite-verdict experiment')
        db.add(project)
        db.flush()
        project_id = project.id

    def evaluate(item):
        cohort, case, document_ids = item
        passages = {key: ' '.join(docs[key]) for key in document_ids}
        gold = [(key, row) for key in document_ids for row in case['evidence'].get(key, [])]
        labels = sorted({LABELS[row['label']] for _, row in gold}) or ['insufficient']
        with Session.begin() as db:
            budget = Budget(max_calls=12, max_strong_calls=4, max_tokens=50000, deadline_seconds=150).model_dump()
            row = Run(project_id=project_id, objective=case['claim'], status='running', started=time.time(),
                      budget=budget | {'max_calls': 4})
            db.add(row)
            db.flush()
            run_id = row.id
        started = time.monotonic()
        try:
            assessment = verify_sources(ModelRouter(run_id).structured, case['claim'], passages, check_opposite=True)
        except Exception as exc:
            return {'cohort': cohort, 'claim_id': case['id'], 'document_ids': document_ids, 'error': type(exc).__name__}
        triggered = assessment.gate.startswith('opposition_')
        baseline = 'insufficient' if triggered else assessment.status
        promoted = triggered and assessment.status == 'contradicted'
        witnesses = [(w.evidence_id, normalize(w.quote)) for part in assessment.parts if part.status == 'opposed' for w in part.witnesses]
        complete = any(row['label'] == 'CONTRADICT' and row['sentences'] and all(
            any(key == doc_id and normalize(docs[doc_id][index]) in quote for key, quote in witnesses)
            for index in row['sentences']
        ) for doc_id, row in gold)
        with Session() as db:
            usage = db.get(Run, run_id).usage
        return {'cohort': cohort, 'claim_id': case['id'], 'document_ids': document_ids, 'gold': labels,
                'baseline': baseline, 'experimental': assessment.status, 'gate': assessment.gate,
                'check_ran': triggered, 'promotion': ('complete_gold' if complete else 'missing_complete_gold') if promoted else None,
                'usage': usage, 'seconds': round(time.monotonic() - started, 3)}

    with ThreadPoolExecutor(max_workers=3) as pool:
        trials = list(pool.map(evaluate, selected))
    reports = {}
    for cohort in sorted({row['cohort'] for row in trials}):
        rows = [row for row in trials if row['cohort'] == cohort]
        scored = [row for row in rows if 'error' not in row]
        reports[cohort] = {'cases': len(rows), 'errors': len(rows) - len(scored),
                           'checks_run': sum(row['check_ran'] for row in scored),
                           'promotions': dict(Counter(row['promotion'] for row in scored if row['promotion'])),
                           'gates': dict(Counter(row['gate'] for row in scored))}
    return {'dataset_sha256': SHA256, 'verification_call_cap': 4,
            'models': {'proposer': settings.model_fast, 'auditor_and_check': settings.model_reasoning},
            'held_out_prior_ids_excluded': len(excluded), 'cohorts': reports, 'trials': trials}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--per-label', type=int, choices=range(1, 17), default=10)
    parser.add_argument('--prior-only', action='store_true', help='Replay development disagreements without resampling the held-out set.')
    parser.add_argument('--prior', nargs='+', type=Path, default=list(Path('evaluation').glob('scifact-*.json')))
    args = parser.parse_args()
    with TemporaryDirectory(prefix='researchpilot-opposition-') as tmp:
        os.environ['DATA_DIR'] = tmp
        os.environ['DATABASE_URL'] = f'sqlite:///{tmp}/opposition.db'
        report = run(args.archive, args.prior, args.per_label, args.prior_only)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report['cohorts'], indent=2))


if __name__ == '__main__':
    main()
