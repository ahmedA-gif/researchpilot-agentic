"""Replay the frozen reranked top three under a four-call verification allowance."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import time

from .scifact import LABELS, SHA256, SOURCE, read_release


def run(archive, comparison, prior_review=None):
    from backend.contracts import Budget
    from backend.db import Project, Run, Session, init_db
    from backend.models import ModelRouter
    from backend.verification import MULTI_SOURCE_PROTOCOL, normalize, verify_sources

    corpus, claims = read_release(archive)
    previous = json.loads(comparison.read_text())
    if previous['sha256'] != SHA256:
        raise ValueError('The frozen ranking uses a different corpus.')
    docs = {str(row['doc_id']): row['abstract'] for row in corpus}
    cases = {row['id']: row for row in claims}
    frozen = [(row['claim_id'], row['rankings']['reranked'][:3])
              for row in previous['trials'] if row['rankings'].get('reranked')]
    prior = {}
    if prior_review:
        prior = {row['claim_id']: row for row in json.loads(prior_review.read_text())['trials']
                 if row['outcome'] == 'abstained_on_labeled_case'}
        frozen = [(cid, ranked) for cid, ranked in frozen if cid in prior]
    init_db()
    with Session.begin() as db:
        project = Project(name='Three-source frozen-ranking benchmark')
        db.add(project)
        db.flush()
        project_id = project.id

    def infer(case):
        cid, ranking = case
        statement = cases[cid]['claim']
        passages = {doc_id: ' '.join(docs[doc_id]) for doc_id in ranking}
        with Session.begin() as db:
            budget = Budget(max_calls=12, max_tokens=50000, deadline_seconds=150).model_dump()
            # Ranking shared with the previous comparison. Reserve eight calls for
            # that fixed ranking and cap the remaining verification at four.
            budget['max_calls'] = 4
            row = Run(project_id=project_id, objective=statement, status='running',
                      started=time.time(), budget=budget)
            db.add(row)
            db.flush()
            run_id = row.id
        try:
            result = verify_sources(ModelRouter(run_id).structured, statement, passages)
            status = result.status
            diagnostics = {'gate': result.gate, 'reason': result.explanation,
                           'parts': [{'part': p.part, 'status': p.status} for p in result.parts]}
            witnesses = []
            for part in result.parts:
                if (status, part.status) not in {('supported', 'supported'), ('contradicted', 'opposed')}:
                    continue
                for witness in part.witnesses:
                    pattern = r'\s+'.join(re.escape(word) for word in witness.quote.split())
                    match = re.search(pattern, passages[witness.evidence_id])
                    if match:
                        witnesses.append({'doc_id': witness.evidence_id, 'span': list(match.span())})
        except Exception as exc:
            status, witnesses = f'error:{type(exc).__name__}', []
            diagnostics = {'gate': 'provider_error'}
        with Session() as db:
            usage = db.get(Run, run_id).usage
        return {'claim_id': cid, 'ranked_ids': ranking, 'status': status, 'witnesses': witnesses, 'usage': usage, 'diagnostics': diagnostics}

    with ThreadPoolExecutor(max_workers=2) as pool:
        trials = list(pool.map(infer, frozen))
    counts = Counter()
    for result in trials:
        gold = cases[result['claim_id']]['evidence']
        status = result['status']
        if prior:
            result['prior_review'] = {
                'gold_rank': next((i for i, doc_id in enumerate(result['ranked_ids'], 1) if doc_id in gold), None),
                'audit_ran': bool(prior[result['claim_id']]['usage']['strong_calls']),
            }
        if status.startswith('error:'):
            label = 'provider_error'
        elif not gold:
            label = 'abstention_without_gold' if status == 'insufficient' else 'decisive_without_gold'
        elif status == 'insufficient':
            label = 'abstained_on_labeled_case'
        else:
            excerpts = {}
            for witness in result['witnesses']:
                start, end = witness['span']
                doc_id = witness['doc_id']
                excerpts.setdefault(doc_id, []).append(normalize(' '.join(docs[doc_id])[start:end]))
            partial = complete = False
            for doc_id, judgments in gold.items():
                for judgment in judgments:
                    if LABELS.get(judgment['label']) != status or doc_id not in excerpts:
                        continue
                    sentences = [normalize(docs[doc_id][index]) for index in judgment['sentences']]
                    partial |= any(quote in sentence or sentence in quote for sentence in sentences for quote in excerpts[doc_id])
                    complete |= bool(sentences) and all(any(sentence in quote for quote in excerpts[doc_id]) for sentence in sentences)
            label = 'complete_gold_rationale' if complete else 'gold_rationale_excerpt' if partial else 'no_matching_gold_rationale'
        result['outcome'] = label
        counts[label] += 1
    return {'source': SOURCE, 'dataset_sha256': SHA256, 'protocol': MULTI_SOURCE_PROTOCOL,
            'cases': len(trials), 'verification_call_cap': 4, 'ranking_call_allowance': 8,
            'outcomes': dict(counts), 'trials': trials}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--comparison', type=Path, default=Path('evaluation/scifact-ablation-results.json'))
    parser.add_argument('--review-abstentions', type=Path, help='Replay only labeled cases the earlier run abstained on.')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix='researchpilot-multisource-') as tmp:
        os.environ['DATA_DIR'] = tmp
        os.environ['DATABASE_URL'] = f'sqlite:///{tmp}/multisource.db'
        report = run(args.archive, args.comparison, args.review_abstentions)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({key: value for key, value in report.items() if key != 'trials'}, indent=2))


if __name__ == '__main__':
    main()
