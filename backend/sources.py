"""Read-only, allowlisted scholarly connectors. Remote text is always untrusted."""
import hashlib
import base64
import math
import json
from functools import lru_cache
from sqlalchemy.orm import defer
import re
import time
from collections import Counter
import httpx
import pymupdf
from sqlalchemy import select, Text, cast
from .config import settings
from .db import Document, Chunk, Record, record
from .ocr import quote_boxes, scan_page


def get_json(url, params=None):
    for attempt in range(3):
        response = httpx.get(url, params=params, timeout=20, headers={'User-Agent': 'ResearchPilot/0.1 (research prototype)'})
        if response.status_code in {429, 502, 503} and attempt < 2:
            time.sleep(2 ** attempt)
            continue
        response.raise_for_status()
        return response.json()
    raise RuntimeError('Source unavailable')


def search_literature(query, limit=8, *, newest=False):
    params = {'search': query, 'per-page': min(limit, 20)}
    if newest:
        params['sort'] = 'publication_date:desc'
    if settings.openalex_api_key:
        params['api_key'] = settings.openalex_api_key
    result = get_json('https://api.openalex.org/works', params)
    papers = []
    for work in result.get('results', []):
        inverted = work.get('abstract_inverted_index') or {}
        words = {index: word for word, indexes in inverted.items() for index in indexes}
        abstract = ' '.join(words[index] for index in sorted(words))
        papers.append({'external_id': work['id'],
                       'institutions': sorted({org['display_name'] for person in work.get('authorships', [])
                                               for org in person.get('institutions', []) if org.get('display_name')})[:50],
                       'references': (work.get('referenced_works') or [])[:300],
                       'topics': [topic['display_name'] for topic in work.get('topics', []) if topic.get('display_name')][:10], 'title': work.get('title') or 'Untitled', 'authors': [a['author']['display_name'] for a in work.get('authorships', [])[:6]], 'year': work.get('publication_year') or 0, 'doi': work.get('doi') or '', 'url': work.get('doi') or work['id'], 'abstract': abstract, 'source': 'OpenAlex'})
    return papers


def import_paper(db, project_id, paper):
    fingerprint = (paper.get('doi') or paper['external_id']).lower().strip()
    fingerprint = fingerprint.removeprefix('https://doi.org/')
    aliases = [fingerprint, f'https://doi.org/{fingerprint}'] if fingerprint.startswith('10.') else [fingerprint]
    existing = db.scalar(select(Document).where(Document.project_id == project_id, Document.fingerprint.in_(aliases)))
    if existing:
        return existing
    doc = Document(project_id=project_id, title=paper['title'], authors=paper.get('authors', []), year=paper.get('year', 0), source=paper.get('source', 'OpenAlex'), url=paper.get('url', ''), doi=paper.get('doi', ''), fingerprint=fingerprint, status='abstract_only' if paper.get('abstract') else 'metadata_only')
    db.add(doc)
    db.flush()
    record(db, project_id, 'metadata', {'document_id': doc.id, **{
        key: paper.get(key, []) for key in ('references', 'topics', 'institutions', 'external_id')
    }})
    if paper.get('abstract'):
        text = paper['abstract'][:20000]
        db.add(Chunk(document_id=doc.id, project_id=project_id, text=text, start=0, end=len(text)))
    mark_stale(db, project_id, doc.id)
    return doc


def mark_stale(db, project_id, document_id):
    affected = db.scalars(select(Record).where(Record.project_id == project_id, Record.kind.in_(['gap', 'report', 'experiment']))).all()
    if affected:
        record(db, project_id, 'update', {'document_id': document_id, 'affected_ids': [r.id for r in affected], 'status': 'needs_revalidation', 'reason': 'New corpus material may change the evidence coverage. Prior snapshots are preserved.'})


def reading_order(page):
    """Keep native column order when long text blocks already flow left then right."""
    middle = page.rect.width / 2
    columns = []
    for x0, _, x1, _, text, _, kind in page.get_text('blocks'):
        if kind or len(text.strip()) < 60:
            continue
        if x1 <= middle:
            columns.append(0)
        elif x0 >= middle:
            columns.append(1)
    native = columns.count(0) >= 2 and columns.count(1) >= 2 and columns == sorted(columns)
    return page.get_text(sort=not native)


def ingest_pdf(db, project_id, data, filename):
    if not data.startswith(b'%PDF-'):
        raise ValueError('The upload is not a PDF document.')
    fingerprint = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Document).where(Document.project_id == project_id, Document.fingerprint == fingerprint))
    if existing:
        return existing
    with pymupdf.open(stream=data, filetype='pdf') as pdf:
        if pdf.is_encrypted or len(pdf) > 100:
            raise ValueError('Use an unlocked PDF with at most 100 pages.')
        title = (pdf.metadata.get('title') or filename.removesuffix('.pdf'))[:500]
        doc = Document(project_id=project_id, title=title, source='Upload', fingerprint=fingerprint, filename=f'{fingerprint}.pdf', pages=len(pdf))
        db.add(doc)
        db.flush()
        count = 0
        for index, page in enumerate(pdf):
            text = reading_order(page)
            if len(text.strip()) < 30:
                words = scan_page(page)
                if words:
                    text = ' '.join(word['text'] for word in words)
                    record(db, project_id, 'ocr_geometry', {
                        'document_id': doc.id, 'page': index + 1, 'words': words,
                    })
            for start in range(0, len(text), 1600):
                span = text[start:start + 1800]
                if len(span.strip()) < 30:
                    continue
                db.add(Chunk(document_id=doc.id, project_id=project_id, page=index + 1, text=span, start=start, end=start + len(span)))
                count += 1
        doc.status = 'indexed' if count else 'needs_ocr'
        from .storage import store_document
        store_document(db,doc,data)
        mark_stale(db, project_id, doc.id)
        return doc


def resolve_doi(doi):
    from urllib.parse import quote
    value = doi.removeprefix('https://doi.org/').strip()
    if not re.fullmatch(r'10\.\d{4,9}/\S+', value):
        raise ValueError('Enter a valid DOI.')
    item = get_json('https://api.crossref.org/works/' + quote(value, safe=''))['message']
    date = item.get('published', {}).get('date-parts', [[0]])
    return {'external_id': value, 'doi': value, 'url': 'https://doi.org/' + value, 'title': (item.get('title') or [value])[0], 'authors': [' '.join([a.get('given', ''), a.get('family', '')]).strip() for a in item.get('author', [])[:6]], 'year': date[0][0], 'source': 'Crossref', 'abstract': re.sub('<[^>]+>', '', item.get('abstract', ''))}


def tokens(text):
    return re.findall(r'[a-z0-9]{2,}', text.lower())


def page_preview(path, page_number, quote, ocr_words=None):
    """Render a bounded local preview and locate a unique quote on its text layer."""
    with pymupdf.open(path) as pdf:
        if not 1 <= page_number <= len(pdf):
            raise ValueError('Page is unavailable.')
        page = pdf[page_number - 1]
        bounds = page.rect
        scale = min(1.5, 1100 / max(bounds.width, bounds.height, 1))
        image = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes('png')
        normalized = ' '.join(quote.split())
        boxes = []
        # MuPDF searches ASCII case-insensitively. Reject ambiguous variants and overlapping matches.
        content = ' '.join(reading_order(page).split())
        folded = content.casefold()
        ambiguous = folded.find(normalized.casefold()) != folded.rfind(normalized.casefold())
        if normalized and normalized in content and not ambiguous:
            for match in page.search_for(normalized):
                rect = (match * page.rotation_matrix) & bounds
                if not rect.is_empty:
                    boxes.append({
                        'left': (rect.x0 - bounds.x0) / bounds.width,
                        'top': (rect.y0 - bounds.y0) / bounds.height,
                        'width': rect.width / bounds.width,
                        'height': rect.height / bounds.height,
                    })
        source = 'pdf_text' if boxes else None
        if not boxes and normalized and not ambiguous:
            # Older scanned uploads can recover geometry on demand.
            words = ocr_words if ocr_words is not None else (scan_page(page) if len(page.get_text().strip()) < 30 else [])
            boxes = quote_boxes(words, normalized)
            if boxes:
                source = 'ocr'
        return {'image': 'data:image/png;base64,' + base64.b64encode(image).decode(),
                'boxes': boxes, 'page': page_number, 'source': source}


class LexicalIndex:
    """BM25 postings reused across queries, with deterministic identifier tie breaks."""
    def __init__(self, passages, tokenize=tokens):
        self.tokenize = tokenize
        self.postings = {}
        self.lengths = {}
        for identifier, passage in passages:
            terms = Counter(self.tokenize(passage))
            self.lengths[identifier] = sum(terms.values())
            for word, frequency in terms.items():
                self.postings.setdefault(word, []).append((identifier, frequency))
        self.average = sum(self.lengths.values()) / max(1, len(self.lengths)) or 1

    def rank(self, query):
        scores = Counter()
        total = len(self.lengths)
        for word in sorted(set(self.tokenize(query))):
            postings = self.postings.get(word, [])
            frequency = len(postings)
            if not frequency:
                continue
            idf = math.log(1 + (total - frequency + .5) / (frequency + .5))
            for identifier, count in postings:
                length_factor = .25 + .75 * self.lengths[identifier] / self.average
                scores[identifier] += idf * count * 2.2 / (count + 1.2 * length_factor)
        return sorted(scores, key=lambda identifier: (-scores[identifier], identifier))


@lru_cache(maxsize=4)
def lexical_index(project_id, passages, tokenize=tokens):
    return LexicalIndex(passages, tokenize)


@lru_cache(maxsize=8192)
def normalized_vector(raw):
    values = json.loads(raw)
    if not values:
        return ()
    norm = math.hypot(*values)
    if not norm or not math.isfinite(norm):
        return ()
    return tuple(v / norm for v in values)


def retrieve(db, project_id, query, limit=10, query_vector=None, *, strategy='hybrid', metrics=None, tokenize=tokens, document_id=None):
    """Read only scoring columns. Content-keyed caches survive edits without stale rankings."""
    started = time.perf_counter()
    scope = Chunk.project_id == project_id
    if document_id:
        scope = scope & (Chunk.document_id == document_id)
    ranks = {}
    if strategy != 'dense' or not query_vector:
        passages = tuple(db.execute(select(Chunk.id, Chunk.text).where(scope).order_by(Chunk.id)))
        lexical = lexical_index(project_id, passages, tokenize).rank(query)
        ranks = {key: 1 / (60 + i) for i, key in enumerate(lexical, 1)}
    dense = []
    if query_vector and strategy != 'lexical':
        norm = math.hypot(*query_vector) or 1
        vector = tuple(v / norm for v in query_vector)
        rows = db.execute(select(Chunk.id, cast(Chunk.embedding, Text)).where(
            scope, Chunk.embedding_model == settings.model_embed, Chunk.embedding.is_not(None)))
        for key, raw in rows:
            values = normalized_vector(raw)
            if len(values) == len(vector):
                dense.append((key, math.sumprod(values, vector)))
        for i, (key, _) in enumerate(sorted(dense, key=lambda pair: (-pair[1], pair[0])), 1):
            ranks[key] = ranks.get(key, 0) + 1 / (60 + i)
    keys = sorted(ranks, key=lambda key: (-ranks[key], key))[:limit]
    selected = {c.id: c for c in db.scalars(select(Chunk).options(defer(Chunk.embedding)).where(scope, Chunk.id.in_(keys)))}
    if metrics is not None:
        metrics.update(strategy=strategy if dense else 'lexical', vectors=len(dense),
                       milliseconds=round(1000 * (time.perf_counter() - started), 2))
    return [selected[key] for key in keys if key in selected]


def find_resources(query):
    results = []
    errors = []
    for source, url, params in [
        ('GitHub', 'https://api.github.com/search/repositories', {'q': query[:150], 'per_page': 4}),
        ('Hugging Face', 'https://huggingface.co/api/models', {'search': query[:100], 'limit': 4}),
    ]:
        try:
            response = get_json(url, params)
            for item in response.get('items', []) if source == 'GitHub' else response:
                results.append({'name': item.get('full_name') or item['id'], 'url': item.get('html_url') or f"https://huggingface.co/{item['id']}", 'source': source, 'license': (item.get('license') or {}).get('spdx_id', 'unverified') if source == 'GitHub' else 'unverified', 'description': item.get('description') or '', 'status': 'candidate', 'linkage': 'Search result; association with a paper has not been verified.'})
        except (httpx.HTTPError, ValueError) as exc:
            errors.append(f'{source}: {type(exc).__name__}')
    return {'resources': results, 'errors': errors}
