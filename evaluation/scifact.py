"""Evaluate research retrieval and the production verifier on public SciFact dev labels."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import random
import tarfile
from tempfile import TemporaryDirectory
import time

SOURCE = 'https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz'
SHA256 = '11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be'
LABELS = {'SUPPORT': 'supported', 'CONTRADICT': 'contradicted'}


def read_release(archive):
    checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
    if checksum != SHA256:
        raise ValueError(f'SciFact release checksum mismatch: {checksum}')
    with tarfile.open(archive, 'r:gz') as package:
        def jsonlines(name):
            with package.extractfile(f'data/{name}.jsonl') as stream:
                return [json.loads(line) for line in stream]
        return jsonlines('corpus'), jsonlines('claims_dev')


def verification_pairs(claims, documents, per_label):
    candidates = {'supported': [], 'contradicted': [], 'insufficient': []}
    for item in claims:
        for doc_id, annotation in sorted(item['evidence'].items()):
            labels = {row['label'] for row in annotation}
            if len(labels) != 1 or next(iter(labels)) not in LABELS:
                continue
            label = LABELS[next(iter(labels))]
            # The unit is a claim/abstract pair with one complete gold rationale.
            rationale = min(tuple(sorted(row['sentences'])) for row in annotation)
            sentences = documents[doc_id]['abstract']
            passage = ' '.join(sentences[i] for i in rationale)
            candidates[label].append((item['id'], doc_id, item['claim'], passage, label))
        if not item['evidence']:
            for cited in item['cited_doc_ids']:
                doc_id = str(cited)
                if doc_id in documents:
                    passage = ' '.join(documents[doc_id]['abstract'])
                    candidates['insufficient'].append((item['id'], doc_id, item['claim'], passage, 'insufficient'))
    rng = random.Random(20261205)
    return [pair for pool in candidates.values() for pair in rng.sample(pool, min(per_label, len(pool)))]


def measure(archive, per_label):
    from backend.sources import LexicalIndex
    corpus, claims = read_release(archive)
    documents = {str(doc['doc_id']): doc for doc in corpus}
    index = LexicalIndex((doc_id, ' '.join(doc['abstract'])) for doc_id, doc in documents.items())
    started = time.monotonic()
    retrieval = []
    for claim in claims:
        gold = set(claim['evidence'])
        if gold:
            ranked = index.rank(claim['claim'])[:20]
            retrieval.append((gold, ranked))
    scores = {f'recall@{k}': round(sum(len(gold.intersection(ranked[:k])) / len(gold) for gold, ranked in retrieval) / len(retrieval), 4) for k in (5, 10, 20)}
    result = {
        'dataset': 'SciFact public development split', 'source': SOURCE, 'sha256': SHA256,
        'retrieval': {'mode': 'production BM25, one indexed passage per abstract', 'documents': len(documents),
                      'queries_with_gold': len(retrieval), 'queries_without_gold_excluded': len(claims) - len(retrieval),
                      **scores, 'ranking_seconds': round(time.monotonic() - started, 3)},
    }
    if per_label:
        result['verification'] = verify_pairs(verification_pairs(claims, documents, per_label))
    return result


def verify_pairs(pairs):
    from backend.config import settings
    from backend.contracts import Budget, Judgment
    from backend.db import Project, Run, Session, init_db
    from backend.models import ModelRouter
    from backend.workflow import CLAIM_VERIFICATION_INSTRUCTION

    init_db()
    with Session.begin() as db:
        project = Project(name='Isolated SciFact evaluation')
        db.add(project)
        db.flush()
        run = Run(project_id=project.id, objective='Measure the claim verifier',
                  status='running', started=time.time(), budget=Budget(max_calls=100).model_dump())
        db.add(run)
        db.flush()
        run_id = run.id

    def predict(pair):
        claim_id, doc_id, statement, passage, expected = pair
        evidence_id = f'scifact-{doc_id}'
        try:
            judgment = ModelRouter(run_id).structured(
                CLAIM_VERIFICATION_INSTRUCTION,
                {'claim': statement, 'evidence_id': evidence_id, 'passage': passage}, Judgment,
            )
            verdict = judgment.verdict if set(judgment.evidence_ids) == {evidence_id} else 'invalid_reference'
        except Exception as exc:
            verdict = f'error:{type(exc).__name__}'
        return {'claim_id': claim_id, 'document_id': doc_id, 'expected': expected, 'predicted': verdict}

    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(predict, pairs))
    with Session() as db:
        usage = db.get(Run, run_id).usage
    confusion = {label: dict(Counter(row['predicted'] for row in rows if row['expected'] == label))
                 for label in ('supported', 'contradicted', 'insufficient')}
    return {'mode': 'paired verifier, gold rationale or cited abstract for insufficient',
            'model': settings.model_fast, 'seed': 20261205, 'pairs': len(rows),
            'accuracy': round(sum(row['expected'] == row['predicted'] for row in rows) / len(rows), 4),
            'confusion': confusion, 'usage': usage, 'seconds': round(time.monotonic() - started, 2),
            'predictions': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--verify-per-label', type=int, choices=range(0, 13), default=0)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix='researchpilot-scifact-') as scratch:
        os.environ['DATA_DIR'] = scratch
        os.environ['DATABASE_URL'] = f'sqlite:///{scratch}/benchmark.db'
        result = measure(args.archive, args.verify_per_label)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({key: value if key != 'verification' else {k: v for k, v in value.items() if k != 'predictions'}
                      for key, value in result.items()}, indent=2))


if __name__ == '__main__':
    main()
