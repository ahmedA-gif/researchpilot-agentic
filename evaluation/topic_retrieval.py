"""Run the hosted dense strategy alongside BM25 on untouched public search topics."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import tarfile

from .nvidia_corpus import run_dataset, time_dataset


COLLECTIONS = {
    'cisi': ('bddb284e19369d153dad90770ae897e19221b0bc50e1329b5a702aa56f5e8483',
             'CISI.ALL', 'CISI.QRY', 'CISI.REL', 'information science'),
    'cran': ('8c48a8412e4a7e6e0dd5af99c959f8d75fdf88135602adc1a56aa22770652d64',
             'cran.all.1400', 'cran.qry', 'cranqrel', 'aeronautics'),
}


def records(text):
    for item in re.split(r'(?m)^\.I +', text)[1:]:
        identifier, _, body = item.partition('\n')
        fields = dict(re.findall(r'(?ms)^\.([A-Z])\s*\n?(.*?)(?=^\.[A-Z](?:\s|$)|\Z)', body))
        yield str(int(identifier)), {key: ' '.join(value.split()) for key, value in fields.items()}


def read_collection(name, archive):
    checksum, corpus_file, query_file, relevance_file, _ = COLLECTIONS[name]
    if hashlib.sha256(archive.read_bytes()).hexdigest() != checksum:
        raise ValueError(f'{name} release checksum mismatch.')
    with tarfile.open(archive) as package:
        def read(member):
            with package.extractfile(member) as stream:
                return stream.read().decode('latin-1').replace('\r\n', '\n')

        documents = {key: ' '.join(fields[field] for field in ('T', 'W') if fields.get(field))
                     for key, fields in records(read(corpus_file))}
        queries = {str(position) if name == 'cran' else key: fields['W']
                   for position, (key, fields) in enumerate(records(read(query_file)), 1) if fields.get('W')}
        relevant = defaultdict(set)
        for line in read(relevance_file).splitlines():
            fields = line.split()
            if not fields:
                continue
            if name == 'cran' and int(fields[2]) not in {1, 2, 3, 4}:
                continue
            relevant[str(int(fields[0]))].add(str(int(fields[1])))
    if relevant.keys() - queries.keys() or any(keys - documents.keys() for keys in relevant.values()):
        raise ValueError('The relevance judgments reference missing queries or documents.')
    cases = [{'id': key, 'claim': query, 'evidence': sorted(relevant[key])}
             for key, query in queries.items() if relevant[key]]
    return documents, cases


def timing_summary(seconds):
    if not seconds:
        return None
    return {'p50_s': round(statistics.median(seconds), 3),
            'p95_s': sorted(seconds)[math.ceil(.95 * len(seconds)) - 1], 'n': len(seconds)}


def benchmark(name, archive, cache, max_requests, probes, index_only=False):
    documents, cases = read_collection(name, archive)
    empty = sorted(key for key, value in documents.items() if not value.strip())
    documents = {key: value for key, value in documents.items() if value.strip()}
    # Spread latency probes across the published query order without consulting relevance scores.
    sample = [cases[i * len(cases) // probes] for i in range(probes)]
    identifiers = {case['id'] for case in sample}
    ordered = sample + [case for case in cases if case['id'] not in identifiers]
    checksum, _, _, _, topic = COLLECTIONS[name]
    report = run_dataset(documents, ordered, checksum, cache, max_requests, 32, probes)
    result = {'collection': name, 'topic': topic, 'source_documents': len(documents) + len(empty),
              'empty_source_document_ids': empty, 'queries_with_empty_gold': sum(
                  bool(set(case['evidence']).intersection(empty)) for case in cases), 'hosted': report}
    if report['complete'] and not index_only:
        sample = [case for case in sample if case['id'] not in report['screened_query_ids']]
        if not sample:
            return result
        app = time_dataset(documents, sample, checksum, cache, profile_vectors=True)
        timing = app['retrieval_samples_seconds'] | app['vector_loading_seconds']
        net = report['query_latency_samples_seconds']
        timing['hosted_query_embedding'] = net
        if len(net) == len(sample):
            for mode in ('dense', 'hybrid'):
                timing[f'{mode}_with_separate_hosted_call'] = [round(a + b, 3) for a, b in
                    zip(timing[f'{mode}_cached_query_vector'], net, strict=True)]
        result |= {'app': app, 'latency': {mode: timing_summary(samples) for mode, samples in timing.items()},
                   'median_fraction_of_bm25_time_from_vector_loading': round(statistics.median(
                       max(0, extra) / total for extra, total in zip(timing['paired_overhead'], timing['bm25'], strict=True)
                   ), 3)}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('collection', choices=COLLECTIONS)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--probes', type=int, choices=range(1, 31), default=12)
    parser.add_argument('--max-requests', type=int, default=95)
    parser.add_argument('--index-only', action='store_true')
    args = parser.parse_args()
    report = benchmark(args.collection, args.archive, args.cache, args.max_requests, args.probes, args.index_only)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'collection': args.collection, 'complete': report['hosted']['complete'],
                      'recall@10': report['hosted'].get('recall@10'), 'latency': report.get('latency')}, indent=2))


if __name__ == '__main__':
    main()
