"""Full-corpus SciFact dense retrieval with a checksum-keyed local ONNX vector cache."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import time

from .scifact import SHA256, read_release


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def encoder(model, tokenizer, token_limit):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(str(model), sess_options=options, providers=['CPUExecutionProvider'])
    tokenizer = Tokenizer.from_file(str(tokenizer))
    tokenizer.enable_truncation(max_length=token_limit)
    tokenizer.enable_padding()
    inputs = {value.name for value in session.get_inputs()}

    def encode(texts):
        batches = []
        for index in range(0, len(texts), 24):
            tokens = tokenizer.encode_batch(texts[index:index + 24])
            data = {
                'input_ids': np.array([item.ids for item in tokens], dtype=np.int64),
                'attention_mask': np.array([item.attention_mask for item in tokens], dtype=np.int64),
                'token_type_ids': np.array([item.type_ids for item in tokens], dtype=np.int64),
            }
            output = session.run(None, {key: data[key] for key in inputs})[0]
            mask = data['attention_mask'][..., None]
            vectors = (output * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1)
            batches.append((vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)).astype(np.float32))
        return np.concatenate(batches) if batches else np.empty((0, 384), dtype=np.float32)
    return encode


def evaluate(archive, model, tokenizer, cache, token_limit=256):
    import numpy as np
    from backend.sources import LexicalIndex

    corpus, cases = read_release(archive)
    documents = {str(row['doc_id']): ' '.join(row['abstract']) for row in corpus}
    ids = sorted(documents)
    evaluated = [row for row in cases if row['evidence']]
    identity = {'dataset_sha256': SHA256, 'encoder_sha256': sha(model),
                'tokenizer_sha256': sha(tokenizer), 'pipeline': f'mean-pool-l2-{token_limit}-v1'}
    tag = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / f'{tag}-corpus.npy'
    query_path = cache / f'{tag}-dev-queries.npy'
    started = time.monotonic()
    cache_hit = path.is_file() and query_path.is_file()
    local_encode = None

    def matrix(file, values):
        nonlocal local_encode
        if file.is_file():
            return np.load(file, allow_pickle=False)
        if local_encode is None:
            local_encode = encoder(model, tokenizer, token_limit)
        vectors = local_encode(values)
        temporary = file.with_suffix(f'.{os.getpid()}.npy')
        np.save(temporary, vectors, allow_pickle=False)
        os.replace(temporary, file)
        return vectors

    corpus_vectors = matrix(path, [documents[cid] for cid in ids])
    queries = matrix(query_path, [row['claim'] for row in evaluated])
    if corpus_vectors.shape[0] != len(ids) or queries.shape[0] != len(evaluated) or corpus_vectors.shape[1] != queries.shape[1]:
        raise ValueError('Cached vector shape does not match the pinned corpus and encoder.')
    index_seconds = time.monotonic() - started
    lexical = LexicalIndex(documents.items())
    scores = queries @ corpus_vectors.T
    ranks = {'bm25': [], 'dense': [], 'hybrid': []}
    outside = []
    for case, distances in zip(evaluated, scores, strict=True):
        gold = set(case['evidence'])
        bm25 = lexical.rank(case['claim'])
        dense = [ids[int(position)] for position in np.argsort(-distances, kind='stable')]
        fused = {}
        for ranking in (bm25, dense):
            for rank, cid in enumerate(ranking, 1):
                fused[cid] = fused.get(cid, 0) + 1 / (60 + rank)
        hybrid = sorted(fused, key=lambda cid: (-fused[cid], cid))
        for mode, ranking in [('bm25', bm25), ('dense', dense), ('hybrid', hybrid)]:
            ranks[mode].append(len(gold & set(ranking[:10])) / len(gold))
        recovered = sorted((gold & set(dense[:10])) - set(bm25[:20]))
        if recovered:
            outside.append({'claim_id': case['id'], 'document_ids': recovered})
    return {'dataset': 'SciFact public development split', 'encoder': 'all-MiniLM-L6-v2 (local ONNX)',
            **identity, 'documents': len(ids), 'labeled_queries': len(evaluated),
            'cache_hit': cache_hit, 'index_or_load_seconds': round(index_seconds, 3),
            'recall@10': {mode: round(sum(values) / len(values), 4) for mode, values in ranks.items()},
            'dense_top10_recoveries_outside_bm25_top20': len(outside), 'recovered_cases': outside}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--tokenizer', type=Path, required=True)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--token-limit', type=int, choices=(64, 128, 256), default=256)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.archive, args.model, args.tokenizer, args.cache, args.token_limit)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({key: value for key, value in result.items() if key != 'recovered_cases'}, indent=2))


if __name__ == '__main__':
    main()
