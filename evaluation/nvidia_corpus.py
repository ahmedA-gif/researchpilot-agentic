"""Measure the production hosted NVIDIA embedding model on the full SciFact corpus."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sqlite3
import statistics
import time
from threading import Lock

import httpx

from .scifact import SHA256, read_release


class RequestLimit(RuntimeError):
    pass


def cache_identity(base, model, checksum=SHA256):
    return hashlib.sha256(f'{checksum}:{base}:{model}:truncate-end:v1'.encode()).hexdigest()


def run(archive, cache, max_requests, batch_size, latency_probes):
    corpus, claims = read_release(archive)
    documents = {str(row['doc_id']): ' '.join(row['abstract']) for row in corpus}
    cases = [claim for claim in claims if claim['evidence']]
    return run_dataset(documents, cases, SHA256, cache, max_requests, batch_size, latency_probes)


def run_dataset(documents, cases, checksum, cache, max_requests, batch_size, latency_probes):
    import numpy as np
    from backend.config import settings
    from backend.sources import LexicalIndex

    if not settings.nvidia_api_key:
        raise RuntimeError('Configure NVIDIA_API_KEY for this benchmark.')
    queries = {str(case['id']): case['claim'] for case in cases}
    base = settings.nvidia_base_url.rstrip('/')
    model = settings.model_embed
    identity = cache_identity(base, model, checksum)
    cache.parent.mkdir(parents=True, exist_ok=True)
    totals = {'requests': 0, 'provider_tokens_reported': 0, 'requests_with_token_counts': 0}
    latencies = []
    lock = Lock()
    with sqlite3.connect(cache) as db, httpx.Client(
        headers={'Authorization': f'Bearer {settings.nvidia_api_key}'}, timeout=30,
    ) as client, ThreadPoolExecutor(max_workers=4) as pool:
        db.execute('CREATE TABLE IF NOT EXISTS vectors (space TEXT, kind TEXT, id TEXT, vector BLOB, PRIMARY KEY(space, kind, id))')
        db.execute('CREATE TABLE IF NOT EXISTS screened (space TEXT, kind TEXT, id TEXT, PRIMARY KEY(space, kind, id))')

        def request(texts, kind, retries=2):
            for attempt in range(retries + 1):
                with lock:
                    if totals['requests'] >= max_requests:
                        raise RequestLimit('Request cap reached; rerun against the same cache to resume.')
                    totals['requests'] += 1
                response = client.post(base + '/embeddings', json={
                    'model': model, 'input': texts, 'input_type': kind, 'truncate': 'END',
                })
                if response.status_code in {429, 503} and attempt < retries:
                    time.sleep(2 ** (attempt + 1))
                    continue
                response.raise_for_status()
                payload = response.json()
                data = sorted(payload['data'], key=lambda row: row['index'])
                if [row['index'] for row in data] != list(range(len(texts))):
                    raise ValueError('Provider did not return a vector for each input.')
                usage = payload.get('usage', {})
                token_count = usage.get('total_tokens', usage.get('prompt_tokens'))
                if token_count is not None:
                    with lock:
                        totals['provider_tokens_reported'] += token_count
                        totals['requests_with_token_counts'] += 1
                vectors = np.array([row['embedding'] for row in data], dtype=np.float32)
                if vectors.ndim != 2 or not np.isfinite(vectors).all() or not vectors.shape[1]:
                    raise ValueError('Invalid embedding matrix.')
                return vectors

        def index(kind, texts):
            if not texts:
                return {}, set()
            saved = {key: np.frombuffer(blob, dtype='<f4') for key, blob in db.execute(
                'SELECT id, vector FROM vectors WHERE space=? AND kind=?', (identity, kind),
            ) if key in texts}
            screened = {key for key, in db.execute('SELECT id FROM screened WHERE space=? AND kind=?', (identity, kind)) if key in texts}
            pending = sorted(set(texts) - set(saved) - screened)
            if not pending:
                return saved, screened
            # Confirm batching with the first real batch before committing parallel work.
            batches = [pending[i:i + batch_size] for i in range(0, len(pending), batch_size)]

            def fetch(keys):
                try:
                    return list(zip(keys, request([texts[key] for key in keys], kind), strict=True))
                except httpx.HTTPStatusError as exc:
                    # Smaller batches preserve every input when the provider rejects a batch.
                    if exc.response.status_code in {413, 422} and len(keys) > 1:
                        middle = len(keys) // 2
                        return fetch(keys[:middle]) + fetch(keys[middle:])
                    if exc.response.status_code == 422 and 'content safety screening' in exc.response.text.lower():
                        return [(keys[0], None)]
                    raise

            def commit(pairs):
                for key, vector in pairs:
                    if vector is None:
                        screened.add(key)
                        db.execute('INSERT OR IGNORE INTO screened VALUES (?, ?, ?)', (identity, kind, key))
                        continue
                    if saved and vector.shape != next(iter(saved.values())).shape:
                        raise ValueError('Provider embedding dimensions changed during indexing.')
                    saved[key] = vector
                    db.execute('INSERT OR REPLACE INTO vectors VALUES (?, ?, ?, ?)',
                               (identity, kind, key, vector.astype('<f4').tobytes()))
                db.commit()

            try:
                commit(fetch(batches[0]))
                # Limit outstanding calls; a failure preserves completed earlier waves.
                for i in range(1, len(batches), 4):
                    for result in pool.map(fetch, batches[i:i + 4]):
                        commit(result)
                    if (i - 1) % 40 == 0:
                        print(f'{kind}: {len(saved)}/{len(texts)} cached', flush=True)
            except (httpx.HTTPError, RequestLimit, ValueError) as exc:
                detail = f' HTTP {exc.response.status_code}' if isinstance(exc, httpx.HTTPStatusError) else ''
                print(f'{kind} stopped: {type(exc).__name__}{detail} ({len(saved)}/{len(texts)} cached)', flush=True)
            return saved, screened

        start = time.monotonic()
        vectors, screened_docs = index('passage', documents)
        corpus_seconds = time.monotonic() - start
        start = time.monotonic()
        qvectors, screened_queries = index('query', queries)
        query_seconds = time.monotonic() - start
        for text in list(queries.values())[:latency_probes]:
            started = time.monotonic()
            try:
                request([text], 'query', retries=0)
            except (httpx.HTTPError, RequestLimit):
                break
            latencies.append(round(time.monotonic() - started, 3))

    complete = len(vectors) + len(screened_docs) == len(documents) and len(qvectors) + len(screened_queries) == len(queries)
    result = {'model': model, 'endpoint': base, 'dataset_sha256': checksum,
              'expected_documents': len(documents), 'embedded_documents': len(vectors),
              'expected_queries': len(queries), 'embedded_queries': len(qvectors),
              'screened_passage_ids': sorted(screened_docs), 'screened_query_ids': sorted(screened_queries),
              'complete': complete, 'batch_size': batch_size, **totals,
              'corpus_seconds_this_run': round(corpus_seconds, 3), 'query_batch_seconds_this_run': round(query_seconds, 3),
              'query_latency_samples_seconds': latencies,
              'query_latency_median_seconds': statistics.median(latencies) if latencies else None}
    if not complete or not vectors or not qvectors:
        return result
    identifiers = sorted(vectors)
    corpus_matrix = np.stack([vectors[key] for key in identifiers])
    corpus_matrix /= np.maximum(np.linalg.norm(corpus_matrix, axis=1, keepdims=True), 1e-12)
    lexical = LexicalIndex(documents.items())
    rows = {'bm25': [], 'dense': [], 'hybrid': []}
    recovered = []
    scoring = time.monotonic()
    query_matrix = np.stack([qvectors.get(str(case['id']), np.zeros(corpus_matrix.shape[1])) for case in cases])
    query_matrix /= np.maximum(np.linalg.norm(query_matrix, axis=1, keepdims=True), 1e-12)
    for case, scores in zip(cases, query_matrix @ corpus_matrix.T, strict=True):
        gold = set(case['evidence'])
        bm25 = lexical.rank(case['claim'])
        dense = [identifiers[i] for i in np.argsort(-scores, kind='stable')] if str(case['id']) in qvectors else []
        fused = {}
        for ranking in (bm25, dense):
            for rank, key in enumerate(ranking, 1):
                fused[key] = fused.get(key, 0) + 1 / (60 + rank)
        for name, ranking in [('bm25', bm25), ('dense', dense), ('hybrid', sorted(fused, key=lambda key: (-fused[key], key)))]:
            rows[name].append(len(gold.intersection(ranking[:10])) / len(gold))
        outside = sorted(gold.intersection(dense[:10]).difference(bm25[:20]))
        if outside:
            recovered.append({'claim_id': case['id'], 'document_ids': outside})
    return result | {'recall@10': {key: round(statistics.mean(values), 4) for key, values in rows.items()},
                     'dense_top10_recoveries_outside_bm25_top20': len(recovered), 'recovered_cases': recovered,
                     'scoring_seconds': round(time.monotonic() - scoring, 3)}


def time_app_retrieval(archive, cache, probes):
    """Measure the app's actual database and ranking path without hosted calls."""
    corpus, claims = read_release(archive)
    documents = {str(row['doc_id']): ' '.join(row['abstract']) for row in corpus}
    cases = [case for case in claims if case['evidence']][:probes]
    return time_dataset(documents, cases, SHA256, cache)


def time_dataset(documents, cases, checksum, cache, *, profile_vectors=False):
    from tempfile import TemporaryDirectory

    import numpy as np
    from sqlalchemy import create_engine, insert, select
    from sqlalchemy.orm import Session, defer

    from backend.config import settings
    from backend.db import Base, Chunk, Document, Project
    from backend.sources import retrieve

    model = settings.model_embed
    identity = cache_identity(settings.nvidia_base_url.rstrip('/'), model, checksum)
    with sqlite3.connect(f'{cache.resolve().as_uri()}?mode=ro', uri=True) as db:
        vectors = {kind: {} for kind in ('passage', 'query')}
        for kind, key, blob in db.execute('SELECT kind, id, vector FROM vectors WHERE space=?', (identity,)):
            vectors[kind][key] = np.frombuffer(blob, dtype='<f4')
        screened = {key for key, in db.execute("SELECT id FROM screened WHERE space=? AND kind='passage'", (identity,))}
    if not documents.keys() <= vectors['passage'].keys() | screened or any(str(case['id']) not in vectors['query'] for case in cases):
        raise ValueError('Complete the hosted corpus benchmark before timing app retrieval.')

    samples = {'bm25': [], 'hybrid_cached_query_vector': []}
    if profile_vectors:
        samples['dense_cached_query_vector'] = []
    loads = {'rows_with_vectors': [], 'rows_without_vectors': []}
    with TemporaryDirectory(prefix='researchpilot-retrieval-') as directory:
        path = Path(directory) / 'timing.db'
        engine = create_engine(f'sqlite:///{path}')
        try:
            Base.metadata.create_all(engine)
            started = time.monotonic()
            with Session(engine) as session, session.begin():
                session.add(Project(id='benchmark', name='Retrieval timing'))
                session.flush()
                session.execute(insert(Document), [
                    {'id': key, 'project_id': 'benchmark', 'title': key, 'fingerprint': key} for key in documents
                ])
                passages = list(documents.items())
                for offset in range(0, len(passages), 128):
                    session.execute(insert(Chunk), [
                        {'id': key, 'project_id': 'benchmark', 'document_id': key, 'text': body,
                         'embedding_model': model if key in vectors['passage'] else '',
                         'embedding': vectors['passage'][key].tolist() if key in vectors['passage'] else None}
                        for key, body in passages[offset:offset + 128]
                    ])
            storage_seconds = time.monotonic() - started
            storage_bytes = path.stat().st_size
            for index, case in enumerate(cases):
                modes = list(samples)
                if index % 2:
                    modes.reverse()
                for mode in modes:
                    vector = vectors['query'][str(case['id'])].tolist() if mode != 'bm25' else None
                    started = time.monotonic()
                    with Session(engine) as session:
                        if mode == 'dense_cached_query_vector':
                            pairs = session.execute(select(Chunk.id, Chunk.embedding).where(
                                Chunk.project_id == 'benchmark', Chunk.embedding_model == model,
                            ).order_by(Chunk.id)).all()
                            matrix = np.array([embedding for _, embedding in pairs], dtype=np.float32)
                            matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12)
                            np.argsort(-(matrix @ np.asarray(vector, dtype=np.float32)), kind='stable')[:10]
                        else:
                            retrieve(session, 'benchmark', case['claim'], query_vector=vector)
                    samples[mode].append(round(time.monotonic() - started, 3))
                if profile_vectors:
                    for mode in list(loads)[::(-1 if index % 2 else 1)]:
                        query = select(Chunk).where(Chunk.project_id == 'benchmark')
                        if mode == 'rows_without_vectors':
                            query = query.options(defer(Chunk.embedding))
                        started = time.monotonic()
                        with Session(engine) as session:
                            rows = session.scalars(query).all()
                            loads[mode].append(round(time.monotonic() - started, 3))
                        del rows
        finally:
            engine.dispose()
    report = {'model': model, 'dataset_sha256': checksum, 'documents': len(documents),
            'query_ids': [case['id'] for case in cases], 'sqlite_index_bytes': storage_bytes,
            'sqlite_bulk_load_seconds': round(storage_seconds, 3),
            'retrieval_samples_seconds': samples,
            'retrieval_median_seconds': {mode: statistics.median(values) for mode, values in samples.items()},
            'production_single_item_passage_requests': len(documents)}
    if profile_vectors:
        report['vector_loading_seconds'] = loads | {'paired_overhead': [round(full - narrow, 3)
            for full, narrow in zip(loads['rows_with_vectors'], loads['rows_without_vectors'], strict=True)]}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--max-requests', type=int, default=190)
    parser.add_argument('--batch-size', type=int, choices=(1, 2, 4, 8, 16, 32, 64), default=32)
    parser.add_argument('--latency-probes', type=int, choices=range(0, 21), default=10)
    parser.add_argument('--app-timing', action='store_true', help='Time app ranking from a complete cached index, without hosted calls.')
    args = parser.parse_args()
    if args.max_requests <= 0:
        parser.error('--max-requests must be positive')
    if args.app_timing:
        if not args.latency_probes:
            parser.error('--app-timing requires at least one latency probe')
        report = time_app_retrieval(args.archive, args.cache, args.latency_probes)
    else:
        report = run(args.archive, args.cache, args.max_requests, args.batch_size, args.latency_probes)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({key: value for key, value in report.items() if key != 'recovered_cases'}, indent=2))


if __name__ == '__main__':
    main()
