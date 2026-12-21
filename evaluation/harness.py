"""Evaluate retrieval and recorded evidence against explicit human annotations.

Usage: python -m evaluation.harness --dataset evaluation/synthetic.json --output /tmp/evaluation.json
Optional --project-id reads the local ledger. Optional --predictions compares saved system outputs.
This module never invokes a model or a scholarly connector.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.config import settings
from backend.db import Base, Chunk, Document, Project, Record, Session
from backend.sources import retrieve

Support = Literal['supported', 'contradicted', 'insufficient']


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class SourceDocument(StrictModel):
    id: str
    title: str
    url: str = ''
    pages: int = Field(default=0, ge=0)


class Passage(StrictModel):
    id: str
    document_id: str
    text: str = Field(min_length=1)
    page: int = Field(default=0, ge=0)
    start: int = Field(default=0, ge=0)
    embedding: list[float] | None = None


class Question(StrictModel):
    id: str
    query: str = Field(min_length=1)
    relevant_evidence_ids: list[str] = Field(min_length=1)
    query_embedding: list[float] | None = None


class ClaimLabel(StrictModel):
    id: str
    statement: str
    evidence_ids: list[str] = Field(default_factory=list)
    quote: str = ''
    expected_support: Support | None = None
    predicted_support: Support | None = None


class Dataset(StrictModel):
    schema_version: Literal['1.0']
    name: str
    synthetic: bool
    annotation_provenance: dict
    embedding_model: str = ''
    documents: list[SourceDocument]
    passages: list[Passage]
    questions: list[Question] = Field(min_length=1)
    claims: list[ClaimLabel] = Field(default_factory=list)

    @model_validator(mode='after')
    def valid_references(self):
        for name in ['documents', 'passages', 'questions', 'claims']:
            rows = getattr(self, name)
            if len({row.id for row in rows}) != len(rows):
                raise ValueError(f'{name} IDs must be unique')
        doc_ids = {doc.id for doc in self.documents}
        passage_ids = {passage.id for passage in self.passages}
        if any(p.document_id not in doc_ids for p in self.passages):
            raise ValueError('A passage references an unknown document')
        if any(not set(q.relevant_evidence_ids).issubset(passage_ids) for q in self.questions):
            raise ValueError('A relevance label references an unknown passage')
        vectors = [p.embedding for p in self.passages if p.embedding is not None] + [q.query_embedding for q in self.questions if q.query_embedding is not None]
        if vectors and not self.embedding_model:
            raise ValueError('Recorded embeddings require an embedding_model identity')
        if vectors and (len({len(v) for v in vectors}) != 1 or not vectors[0]):
            raise ValueError('All recorded vectors must have the same nonzero dimension')
        if any(not math.isfinite(number) for vector in vectors for number in vector):
            raise ValueError('Vectors must contain finite values')
        if not self.synthetic and not self.annotation_provenance.get('labelers'):
            raise ValueError('Scientific evaluation requires recorded human labelers')
        return self


def retrieval_metrics(questions, rankings, k):
    rows = []
    for question in questions:
        # Duplicate retrieved IDs cannot inflate recall or precision.
        predicted = list(dict.fromkeys(rankings.get(question.id, [])))[:k]
        relevant = set(question.relevant_evidence_ids)
        hits = relevant.intersection(predicted)
        rows.append({'question_id': question.id, 'retrieved': predicted, 'relevant_count': len(relevant), 'hits': len(hits), 'recall': len(hits) / len(relevant), 'precision_at_k': len(hits) / k, 'hit': bool(hits)})
    return {'questions_scored': len(rows), 'recall_at_k': sum(row['recall'] for row in rows) / len(rows) if rows else None, 'precision_at_k': sum(row['precision_at_k'] for row in rows) / len(rows) if rows else None, 'hit_rate_at_k': sum(row['hit'] for row in rows) / len(rows) if rows else None, 'per_question': rows}


def claim_metrics(claims: list[ClaimLabel], chunks: dict, documents: dict):
    total_citations = valid_citations = quotes_checked = quotes_found = 0
    invalid_references = []
    labeled = [claim for claim in claims if claim.expected_support is not None]
    predicted = [claim for claim in claims if claim.predicted_support is not None]
    paired = [claim for claim in claims if claim.expected_support is not None and claim.predicted_support is not None]
    confusion = {expected: {observed: 0 for observed in ['supported', 'contradicted', 'insufficient']} for expected in ['supported', 'contradicted', 'insufficient']}
    for claim in claims:
        for evidence_id in claim.evidence_ids:
            total_citations += 1
            chunk = chunks.get(evidence_id)
            doc = documents.get(chunk.document_id) if chunk else None
            valid = bool(chunk and doc and chunk.start >= 0 and chunk.end - chunk.start == len(chunk.text) and chunk.page >= 0 and (not doc.pages or chunk.page <= doc.pages))
            if valid:
                valid_citations += 1
            else:
                invalid_references.append({'claim_id': claim.id, 'evidence_id': evidence_id})
        if claim.quote:
            quotes_checked += 1
            quote = ' '.join(claim.quote.split())
            quotes_found += any(quote in ' '.join(chunks[eid].text.split()) for eid in claim.evidence_ids if eid in chunks)
        if claim in paired:
            confusion[claim.expected_support][claim.predicted_support] += 1
    rates = lambda rows, field: {label: sum(getattr(row, field) == label for row in rows) / len(rows) if rows else None for label in ['supported', 'contradicted', 'insufficient']}
    return {
        'claims_scored': len(claims), 'citations_scored': total_citations,
        'citation_location_validity': valid_citations / total_citations if total_citations else None,
        'invalid_citation_references': invalid_references,
        'claims_without_citations': sum(not claim.evidence_ids for claim in claims),
        'quotes_checked': quotes_checked, 'quote_match_rate': quotes_found / quotes_checked if quotes_checked else None,
        'human_labeled_claims': len(labeled), 'human_support_rates': rates(labeled, 'expected_support'),
        'model_assessed_claims': len(predicted), 'model_assessed_support_rates': rates(predicted, 'predicted_support'),
        'paired_label_count': len(paired),
        'support_classification_accuracy': sum(c.expected_support == c.predicted_support for c in paired) / len(paired) if paired else None,
        'support_confusion_matrix': confusion,
        'interpretation': 'Citation validity checks recorded IDs and span metadata. Quote matching checks source text containment. Neither metric alone establishes claim entailment. Human support rates and model judgments are reported separately.',
    }


@contextmanager
def dataset_database(dataset):
    engine = create_engine('sqlite://', poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory.begin() as db:
        db.add(Project(id='evaluation', name=dataset.name))
        db.flush()
        for source in dataset.documents:
            db.add(Document(id=source.id, project_id='evaluation', title=source.title, fingerprint=source.id, url=source.url, pages=source.pages))
        db.flush()
        for passage in dataset.passages:
            db.add(Chunk(id=passage.id, project_id='evaluation', document_id=passage.document_id, text=passage.text, page=passage.page, start=passage.start, end=passage.start + len(passage.text), embedding=passage.embedding, embedding_model=dataset.embedding_model))
    try:
        with factory() as db:
            yield db
    finally:
        engine.dispose()


def evaluate(dataset: Dataset, k=10, project_id=None, predictions=None):
    if k < 1:
        raise ValueError('k must be positive')
    context = Session() if project_id else dataset_database(dataset)
    with context as db:
        pid = project_id or 'evaluation'
        if project_id and not db.get(Project, project_id):
            raise ValueError('Evaluation project does not exist')
        chunks = {chunk.id: chunk for chunk in db.scalars(select(Chunk).where(Chunk.project_id == pid)).all()}
        documents = {doc.id: doc for doc in db.scalars(select(Document).where(Document.project_id == pid)).all()}
        required = {eid for question in dataset.questions for eid in question.relevant_evidence_ids}
        if not required.issubset(chunks):
            raise ValueError('Annotated evidence IDs are missing from the evaluated corpus')
        if project_id and any(p.id in chunks and p.text != chunks[p.id].text for p in dataset.passages):
            raise ValueError('Source text changed since annotation; review labels against the current corpus')
        lexical = {q.id: [c.id for c in retrieve(db, pid, q.query, limit=k)] for q in dataset.questions}
        hybrid_questions = [q for q in dataset.questions if q.query_embedding is not None]
        hybrid = {}
        # Retrieval code accepts one configured embedding space. This offline CLI
        # evaluates a recorded space in isolation, then restores application config.
        original_model = settings.model_embed
        try:
            if dataset.embedding_model:
                settings.model_embed = dataset.embedding_model
            compatible = [c for c in chunks.values() if c.embedding is not None and c.embedding_model == settings.model_embed]
            if not compatible:
                hybrid_questions = []
            for question in hybrid_questions:
                if any(len(c.embedding) != len(question.query_embedding) for c in compatible):
                    raise ValueError('Recorded query and corpus embedding dimensions differ')
                hybrid[question.id] = [c.id for c in retrieve(db, pid, question.query, limit=k, query_vector=question.query_embedding)]
        finally:
            settings.model_embed = original_model
        claims = dataset.claims
        if project_id:
            annotations = {claim.id: claim for claim in dataset.claims}
            claims = []
            for item in db.scalars(select(Record).where(Record.project_id == pid, Record.kind == 'claim')).all():
                status = item.body.get('status')
                annotation = annotations.get(item.id)
                claims.append(ClaimLabel(id=item.id, statement=item.body.get('statement', ''), evidence_ids=item.body.get('evidence_ids', []), quote=item.body.get('quote', ''), predicted_support=status if status in {'supported', 'contradicted', 'insufficient'} else None, expected_support=annotation.expected_support if annotation else None))
        lexical_metrics = retrieval_metrics(dataset.questions, lexical, k)
        hybrid_metrics = retrieval_metrics(hybrid_questions, hybrid, k)
        paired_lexical = retrieval_metrics(hybrid_questions, lexical, k)
        results = {
            'schema_version': '1.0', 'evaluated_at': time.time(), 'dataset': dataset.name,
            'synthetic': dataset.synthetic, 'project_id': project_id,
            'annotation_provenance': dataset.annotation_provenance,
            'configuration': {'k': k, 'embedding_model': dataset.embedding_model or None, 'provider_calls': 0, 'retrieval': 'application BM25 / exact dense ranking / reciprocal-rank fusion', 'reranking': False},
            'corpus': {'documents': len(documents), 'passages': len(chunks), 'content_hash': hashlib.sha256(json.dumps(sorted((c.id, c.document_id, c.text) for c in chunks.values())).encode()).hexdigest()},
            'retrieval': {'lexical': lexical_metrics, 'hybrid': hybrid_metrics, 'paired_question_count': len(hybrid_questions), 'paired_recall_delta_hybrid_minus_lexical': hybrid_metrics['recall_at_k'] - paired_lexical['recall_at_k'] if hybrid_questions else None},
            'claims': claim_metrics(claims, chunks, documents),
            'comparisons': [],
            'limitations': ['Synthetic fixture scores validate software behavior only.' if dataset.synthetic else 'Results apply only to the annotated corpus and question set.', 'No scientific acceptance threshold is declared achieved by this harness.', 'Report per-question scores and annotation coverage alongside averages.'],
        }
        if predictions:
            results['comparisons'] = compare_predictions(dataset, predictions, k, chunks, documents)
        return results


def compare_predictions(dataset, payload, k, chunks, documents):
    """Score saved outputs for baselines or ablations; never generate outputs here."""
    systems = payload.get('systems', [])
    names = [system['name'] for system in systems]
    if len(names) != len(set(names)):
        raise ValueError('Comparison system names must be unique')
    known_questions = {question.id for question in dataset.questions}
    known_claims = {claim.id: claim for claim in dataset.claims}
    result = []
    for system in systems:
        rankings = system.get('retrievals', {})
        if not set(rankings).issubset(known_questions):
            raise ValueError('Saved predictions reference unknown questions')
        labels = []
        for raw in system.get('claims', []):
            predicted = ClaimLabel.model_validate(raw)
            reference = known_claims.get(predicted.id)
            if reference and reference.statement != predicted.statement:
                raise ValueError('A prediction changed the statement attached to an annotated claim ID')
            # Never accept a system-generated expected label as human ground truth.
            predicted.expected_support = reference.expected_support if reference else None
            labels.append(predicted)
        result.append({'name': system['name'], 'variant': system.get('variant', 'baseline'), 'configuration': system.get('configuration', {}), 'questions_with_saved_predictions': len(rankings), 'retrieval': retrieval_metrics(dataset.questions, rankings, k), 'claims': claim_metrics(labels, chunks, documents)})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--project-id')
    parser.add_argument('--predictions', type=Path)
    parser.add_argument('--k', type=int, default=10)
    args = parser.parse_args()
    dataset = Dataset.model_validate_json(args.dataset.read_text())
    predictions = json.loads(args.predictions.read_text()) if args.predictions else None
    result = evaluate(dataset, args.k, args.project_id, predictions)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    scope = 'SYNTHETIC SOFTWARE FIXTURE' if dataset.synthetic else 'ANNOTATED CORPUS'
    print(f'{scope}: {result["retrieval"]["lexical"]["questions_scored"]} questions scored. Report: {args.output}')
    print('No scientific quality target is asserted by this run.')


if __name__ == '__main__':
    main()
