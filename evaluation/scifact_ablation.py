"""Budgeted retrieval comparison and label-isolated source-to-citation evaluation.

The public SciFact dev split is not blind to model training. This evaluation hides
labels and excludes all claim IDs used in the earlier paired-verifier evaluation.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace

from .scifact import LABELS, SHA256, SOURCE, read_release

POOL = 6
OUTPUT_K = 3
PILOT_CASES = 12
TRIAL_CALLS = 12
TRIAL_TOKENS = 50000
SEED = 'researchpilot-scifact-ablation-v1'
MODES = ('bm25', 'hybrid', 'reranked')


def frozen_cases(claims, previous_ids, count=PILOT_CASES):
    cases = [row for row in claims if row['id'] not in previous_ids]
    return sorted(cases, key=lambda row: hashlib.sha256(f'{SEED}:{row["id"]}'.encode()).digest())[:count]


def cosine(left, right):
    return sum(a * b for a, b in zip(left, right, strict=True)) / (
        (math.sqrt(sum(v * v for v in left)) or 1) * (math.sqrt(sum(v * v for v in right)) or 1)
    )


def trial(router, query, chunks):
    from backend.models import BudgetExceeded, ProviderUnavailable
    from backend.verification import verify_claim
    import httpx

    start = time.monotonic()
    lexical_ids = [chunk.id for chunk in chunks]
    result = {'rankings': {'bm25': lexical_ids[:OUTPUT_K]}, 'errors': {}}
    if not chunks:
        return result | {'citation': {'status': 'insufficient', 'document_id': None}, 'seconds': 0}
    try:
        vectors = router.embed([chunk.text for chunk in chunks])
        query_vector = router.embed([query], input_type='query')[0]
        dense = sorted(zip(chunks, vectors), key=lambda pair: (-cosine(query_vector, pair[1]), pair[0].id))
        dense_rank = {chunk.id: index for index, (chunk, _) in enumerate(dense, 1)}
        lexical_rank = {cid: index for index, cid in enumerate(lexical_ids, 1)}
        hybrid = sorted(chunks, key=lambda chunk: (
            -(1 / (60 + dense_rank[chunk.id]) + 1 / (60 + lexical_rank[chunk.id])), chunk.id,
        ))
        result['rankings']['hybrid'] = [chunk.id for chunk in hybrid[:OUTPUT_K]]
        reranked = router.rerank(query, hybrid)
        if sorted(chunk.id for chunk in reranked) != sorted(lexical_ids):
            raise ValueError('Incomplete ranking response.')
        result['rankings']['reranked'] = [chunk.id for chunk in reranked[:OUTPUT_K]]
        candidate = reranked[0]
        assessed = verify_claim(router.structured, query, candidate.text, candidate.id)
        detail = {'status': assessed.status, 'document_id': candidate.id}
        if assessed.quote:
            # Use the source's original whitespace and exact character coordinates.
            import re
            pattern = r'\s+'.join(re.escape(term) for term in assessed.quote.split())
            match = re.search(pattern, candidate.text)
            if match:
                detail['citation_span'] = [match.start(), match.end()]
                detail['citation_quote'] = match[0]
            else:
                detail['status'] = 'insufficient'
        result['citation'] = detail
    except (BudgetExceeded, ProviderUnavailable, httpx.HTTPError, IndexError, KeyError, ValueError) as exc:
        result['errors']['trial'] = type(exc).__name__
    result['seconds'] = round(time.monotonic() - start, 3)
    return result


def score(trials, labels, documents):
    common = [row for row in trials if all(mode in row['rankings'] for mode in MODES)]
    comparable = [row for row in common if labels[row['claim_id']]]
    retrieval = {}
    for mode in MODES:
        recall = [len(set(row['rankings'][mode]) & set(labels[row['claim_id']])) / len(labels[row['claim_id']])
                  for row in comparable]
        retrieval[mode] = {'completed': sum(mode in row['rankings'] for row in trials),
                           f'paired_recall@{OUTPUT_K}': round(sum(recall) / len(recall), 4) if recall else None}
    outcomes = Counter()
    for row in trials:
        relevant = labels[row['claim_id']]
        citation = row.get('citation')
        if not citation:
            outcomes['pipeline_error'] += 1
            continue
        if not relevant:
            label = 'correct_abstention' if citation['status'] == 'insufficient' else 'decisive_without_gold'
            outcomes[label] += 1
            continue
        doc_id = citation['document_id']
        if doc_id not in relevant:
            outcomes['gold_document_not_selected'] += 1
            continue
        gold = [item for item in relevant[doc_id] if LABELS.get(item['label']) == citation['status']]
        if not gold:
            outcomes['wrong_or_insufficient_verdict'] += 1
            continue
        quote = citation.get('citation_quote', '')
        if not quote:
            outcomes['missing_exact_citation'] += 1
            continue
        sentences = documents[doc_id]['abstract']
        normalized_quote = ' '.join(quote.split())
        rationales = [[' '.join(sentences[index].split()) for index in item['sentences']] for item in gold]
        if any(all(sentence in normalized_quote for sentence in group) for group in rationales):
            outcomes['matched_label_and_full_rationale'] += 1
        elif any(any(sentence in normalized_quote or normalized_quote in sentence for sentence in group)
                 for group in rationales):
            outcomes['matched_label_and_rationale_excerpt'] += 1
        else:
            outcomes['matched_label_without_gold_sentence'] += 1
    return {'paired_queries_with_positive_labels': len(comparable), 'retrieval': retrieval,
            'end_to_end': dict(outcomes)}


def score_saved_report(result, corpus, claims):
    from backend.citations import supported_finding

    documents = {str(row['doc_id']): row for row in corpus}
    claims_by_id = {row['id']: row for row in claims}
    emitted = 0
    correctly_cited = 0
    for row in result['trials']:
        citation = row.get('citation')
        if not citation or 'citation_span' not in citation:
            continue
        doc_id = citation['document_id']
        source = documents[doc_id]
        left, right = citation['citation_span']
        citation['citation_quote'] = ' '.join(source['abstract'])[left:right]
        claim = claims_by_id[row['claim_id']]
        finding = supported_finding(1, {'status': citation['status'], 'statement': claim['claim'],
                                        'evidence_ids': [doc_id]},
                                     SimpleNamespace(title=source['title'], year=None, url=''))
        if finding:
            emitted += 1
            if doc_id in finding.reference and any(
                LABELS.get(label['label']) == 'supported' for label in claim['evidence'].get(doc_id, [])
            ):
                correctly_cited += 1
    result.update(score(result['trials'], {row['id']: row['evidence'] for row in claims}, documents))
    result['report_assembly'] = {'supported_findings_emitted': emitted,
                                 'emitted_with_human_labeled_supporting_document': correctly_cited}
    for row in result['trials']:
        row.get('citation', {}).pop('citation_quote', None)
    return result


def run_benchmark(archive, baseline, count):
    from backend.config import settings
    from backend.contracts import Budget
    from backend.db import Project, Run, Session, init_db
    from backend.models import ModelRouter
    from backend.sources import LexicalIndex
    from backend.verification import PROTOCOL

    if not settings.nvidia_api_key or not settings.nvidia_rerank_url:
        raise SystemExit('Configure NVIDIA_API_KEY and NVIDIA_RERANK_URL before live evaluation.')
    corpus, claims = read_release(archive)
    previous_ids = {item['claim_id'] for item in json.loads(baseline.read_text())['verification']['predictions']}
    selection = frozen_cases(claims, previous_ids, count)
    # The runner receives only IDs and unlabelled query text. Labels are used below at scoring.
    queries = [(row['id'], row['claim']) for row in selection]
    docs = {str(row['doc_id']): row for row in corpus}
    texts = {doc_id: ' '.join(row['abstract']) for doc_id, row in docs.items()}
    index = LexicalIndex(texts.items())
    init_db()
    with Session.begin() as db:
        project = Project(name='Isolated retrieval and citation benchmark')
        db.add(project)
        db.flush()
        project_id = project.id

    def execute(case):
        cid, query = case
        with Session.begin() as db:
            run = Run(project_id=project_id, objective=query, status='running', started=time.time(),
                      budget=Budget(max_calls=TRIAL_CALLS, max_tokens=TRIAL_TOKENS, deadline_seconds=180).model_dump())
            db.add(run)
            db.flush()
            run_id = run.id
        candidates = [SimpleNamespace(id=doc_id, text=texts[doc_id]) for doc_id in index.rank(query)[:POOL]]
        measured = trial(ModelRouter(run_id), query, candidates)
        with Session() as db:
            usage = db.get(Run, run_id).usage
        # Published results record offsets and identifiers, not copyrighted raw passages.
        return measured | {'claim_id': cid, 'usage': usage}

    with ThreadPoolExecutor(max_workers=2) as pool:
        trials = list(pool.map(execute, queries))
    return {'dataset': 'SciFact public development split, labels hidden during inference',
            'source': SOURCE, 'sha256': SHA256, 'verifier_protocol': PROTOCOL,
            'selection_seed': SEED, 'excluded_prior_claims': len(previous_ids), 'cases': len(queries),
            'corpus_size': len(docs), 'shared_bm25_candidate_pool': POOL, 'returned_per_mode': OUTPUT_K,
            'max_model_calls_per_trial': TRIAL_CALLS, 'max_tokens_per_trial': TRIAL_TOKENS,
            'models': {'embedding': settings.model_embed, 'reranking': settings.model_rerank,
                       'verifier': settings.model_fast, 'contradiction_check': settings.model_reasoning},
            'trials': trials}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--baseline', type=Path, default=Path('evaluation/scifact-dev-results.json'))
    parser.add_argument('--cases', type=int, choices=range(1, PILOT_CASES + 1), default=PILOT_CASES)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--rescore', type=Path, help='Score saved trials without calling the provider.')
    args = parser.parse_args()
    with TemporaryDirectory(prefix='researchpilot-ablation-') as data:
        os.environ['DATA_DIR'] = data
        os.environ['DATABASE_URL'] = f'sqlite:///{data}/evaluation.db'
        if args.rescore:
            result = json.loads(args.rescore.read_text())
            if result['sha256'] != SHA256:
                raise ValueError('Saved trials use a different corpus release.')
        else:
            result = run_benchmark(args.archive, args.baseline, args.cases)
        result = score_saved_report(result, *read_release(args.archive))
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({key: value for key, value in result.items() if key != 'trials'}, indent=2))


if __name__ == '__main__':
    main()
