"""Prepare position-annotation packets and score independent reviewers against saved overlays."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
import random

import pymupdf

from backend.sources import page_preview


def save_json(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n')


def fixture_cases(folder):
    from reportlab.pdfgen import canvas

    folder.mkdir(parents=True, exist_ok=True)
    cases = [
        ('columns', 'multi-column', 'Hybrid search recovered five additional papers.', False),
        ('table', 'table', 'Citation recall: 86 percent', False),
        ('scan', 'noisy scan', 'The pilot used three independent reviewers.', True),
        ('repeat', 'multi-column', 'The evaluation used a fixed budget.', False),
        ('absent', 'noisy scan', 'The study included a second control group.', True),
        ('table-repeat', 'table', 'Dataset: validation split', False),
    ]
    manifest = []
    for case_id, kind, quote, scan in cases:
        target = folder / f'{case_id}.pdf'
        pdf = canvas.Canvas(str(target), pagesize=(612, 460), invariant=1)
        pdf.setFont('Helvetica-Bold', 19)
        pdf.drawString(45, 409, 'Research methods and evidence')
        pdf.setFont('Helvetica', 11)
        pdf.drawString(45, 381, 'Synthetic document for PDF evidence evaluation.')
        if kind == 'table':
            pdf.setLineWidth(.55)
            for y in (345, 316, 287, 258):
                pdf.line(45, y, 565, y)
            for x in (45, 290, 565):
                pdf.line(x, 258, x, 345)
            pdf.drawString(58, 328, 'Search settings')
            pdf.drawString(303, 328, 'Evaluation results')
            pdf.drawString(58, 300, 'Dataset: validation split')
            pdf.drawString(303, 300, 'Citation recall: 86 percent')
            pdf.drawString(58, 271, 'Budget: twelve requests')
            pdf.drawString(303, 271, 'Dataset: validation split')
        elif kind == 'multi-column':
            pdf.drawString(45, 324, 'Retrieval protocol')
            pdf.drawString(45, 297, 'The evaluation used a fixed budget.')
            pdf.drawString(325, 324, 'Verification outcomes')
            pdf.drawString(325, 297, 'Hybrid search recovered five additional papers.')
            pdf.drawString(325, 272, 'The evaluation used a fixed budget.')
            pdf.line(305, 245, 305, 344)
        else:
            rng = random.Random(501)
            pdf.setFillGray(.78)
            for _ in range(200):
                pdf.rect(rng.randrange(35, 575), rng.randrange(85, 350), .7, .7, fill=1, stroke=0)
            pdf.setFillGray(.08)
            pdf.drawString(45, 310, 'The pilot used three independent reviewers.')
            pdf.drawString(45, 284, 'Each reviewer inspected the source independently.')
        pdf.showPage()
        pdf.save()
        if scan:
            with pymupdf.open(target) as digital, pymupdf.open() as scanned:
                raster = digital[0].get_pixmap(matrix=pymupdf.Matrix(1.45, 1.45), alpha=False)
                page = scanned.new_page(width=612, height=460)
                page.insert_image(page.rect, pixmap=raster)
                contents = scanned.tobytes()
            target.write_bytes(contents)
        manifest.append({'id': case_id, 'category': kind, 'source': target.name, 'page': 1, 'quote': quote,
                         'sha256': hashlib.sha256(target.read_bytes()).hexdigest()})
    save_json(folder / 'cases.json', manifest)


def load_cases(manifest):
    cases = json.loads(manifest.read_text())
    if not cases or len({row['id'] for row in cases}) != len(cases):
        raise ValueError('Manifest needs unique case IDs.')
    for row in cases:
        path = (manifest.parent / row['source']).resolve()
        if not path.is_relative_to(manifest.parent.resolve()) or hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError(f"Source changed for {row['id']}.")
    return cases


def identity(manifest):
    return hashlib.sha256(manifest.read_bytes()).hexdigest()


def blind_id(benchmark_id, reviewer, case_id):
    return hashlib.sha256(f'{benchmark_id}:{reviewer}:{case_id}'.encode()).hexdigest()[:16]


def packet(manifest, reviewer, output, selected=None):
    cases = load_cases(manifest)
    benchmark_id = identity(manifest)
    items = []
    for row in cases:
        if selected is not None and row['id'] not in selected:
            continue
        # Render without a quote; the packet never contains predicted boxes.
        page = page_preview(manifest.parent / row['source'], row['page'], '')
        items.append({'id': blind_id(benchmark_id, reviewer, row['id']), 'quote': row['quote'], 'image': page['image']})
    items.sort(key=lambda item: item['id'])
    payload = json.dumps({'benchmark': benchmark_id, 'reviewer': reviewer, 'cases': items}).replace('<', '\\u003c')
    template = Path(__file__).with_name('pdf_review.html').read_text()
    output.write_text(template.replace('/* REVIEW_DATA */', payload))


def box_area(b):
    return b['width'] * b['height']


def iou(a, b):
    width = max(0, min(a['left'] + a['width'], b['left'] + b['width']) - max(a['left'], b['left']))
    height = max(0, min(a['top'] + a['height'], b['top'] + b['height']) - max(a['top'], b['top']))
    overlap = width * height
    return overlap / (box_area(a) + box_area(b) - overlap)


def box_match(a, b, threshold=.5):
    """Every expected and returned line must have a distinct overlapping partner."""
    if len(a) != len(b):
        return False
    matches = {}
    def assign(index, seen):
        for j, box in enumerate(b):
            if j not in seen and iou(a[index], box) >= threshold:
                seen.add(j)
                if j not in matches or assign(matches[j], seen):
                    matches[j] = index
                    return True
        return False
    return all(assign(i, set()) for i in range(len(a)))


def read_annotations(path, benchmark_id, ids):
    data = json.loads(path.read_text())
    if not isinstance(data.get('reviewer'), str) or not data['reviewer'].strip():
        raise ValueError('Annotations require a reviewer ID.')
    mapping = {blind_id(benchmark_id, data['reviewer'], case): case for case in ids}
    if data['benchmark'] != benchmark_id or set(data['responses']) != set(mapping):
        raise ValueError('Annotations must cover every case in the same frozen packet.')
    for response in data['responses'].values():
        boxes = response['boxes']
        if response['decision'] not in {'mark', 'abstain'} or bool(boxes) != (response['decision'] == 'mark') or len(boxes) > 25:
            raise ValueError('Choose abstain or draw between one and 25 rectangles.')
        if 'reason' in response and (response['decision'] != 'abstain' or response['reason'] not in {'ambiguous', 'missing', 'unreadable'}):
            raise ValueError('An abstention reason must be missing, ambiguous, or unreadable.')
        for b in boxes:
            if not (0 <= b['left'] < 1 and 0 <= b['top'] < 1 and 0 < b['width'] <= 1 - b['left'] + 1e-8
                    and 0 < b['height'] <= 1 - b['top'] + 1e-8):
                raise ValueError('Rectangle outside the page bounds.')
    return data | {'responses': {mapping[key]: response for key, response in data['responses'].items()}}


def predictions(manifest):
    cases = load_cases(manifest)
    return {'benchmark': identity(manifest), 'cases': {
        row['id']: page_preview(manifest.parent / row['source'], row['page'], row['quote'])['boxes']
        for row in cases
    }}


def disagreement_ids(left, right):
    return {cid for cid, a in left['responses'].items()
            if a['decision'] != right['responses'][cid]['decision']
            or (a.get('reason') and right['responses'][cid].get('reason') and a['reason'] != right['responses'][cid]['reason'])
            or not box_match(a['boxes'], right['responses'][cid]['boxes'])}


def read_pair(manifest, first, second):
    cases = load_cases(manifest)
    benchmark_id = identity(manifest)
    ids = {row['id'] for row in cases}
    left, right = (read_annotations(file, benchmark_id, ids) for file in (first, second))
    if not left['reviewer'] or not right['reviewer'] or left['reviewer'].strip().casefold() == right['reviewer'].strip().casefold():
        raise ValueError('Two different reviewer IDs are required.')
    return cases, benchmark_id, left, right


def score(manifest, first, second, predicted, adjudicated=None):
    cases, benchmark_id, left, right = read_pair(manifest, first, second)
    ids = {row['id'] for row in cases}
    if predicted['benchmark'] != benchmark_id or set(predicted['cases']) != ids:
        raise ValueError('Predictions must match the frozen packet.')
    disputed = disagreement_ids(left, right)
    adjudicator = read_annotations(adjudicated, benchmark_id, disputed) if adjudicated else None
    if adjudicator and adjudicator['reviewer'].strip().casefold() in {
        left['reviewer'].strip().casefold(), right['reviewer'].strip().casefold(),
    }:
        raise ValueError('The adjudicator must be a different reviewer.')
    outcomes = {}
    for case in cases:
        cid = case['id']
        a, b = left['responses'][cid], right['responses'][cid]
        boxes = predicted['cases'][cid]
        if cid in disputed and adjudicator:
            a = b = adjudicator['responses'][cid]
        if cid in disputed and not adjudicator:
            outcome = 'reviewer_disagreement'
        elif a['decision'] == 'abstain':
            outcome = 'false_highlight' if boxes else 'correct_abstention'
        elif not boxes:
            outcome = 'missed_highlight'
        else:
            outcome = 'correct_highlight' if box_match(boxes, a['boxes']) and box_match(boxes, b['boxes']) else 'incorrect_geometry'
        outcomes[cid] = {'category': case['category'], 'outcome': outcome,
                         'adjudicated': bool(adjudicator and cid in disputed)}
        if outcome in {'false_highlight', 'correct_abstention'}:
            outcomes[cid]['abstention_reason'] = a.get('reason') or b.get('reason') or 'unspecified'
    def summarize(values):
        values = list(values)
        counts = Counter(value['outcome'] for value in values)
        target = sum(counts[name] for name in ('correct_highlight', 'missed_highlight', 'incorrect_geometry'))
        negatives = counts['correct_abstention'] + counts['false_highlight']
        reasons = {}
        for value in values:
            if reason := value.get('abstention_reason'):
                reasons.setdefault(reason, Counter())[value['outcome']] += 1
        return {
            'cases': len(values),
            'counts': dict(counts),
            'highlight_cases': target,
            'abstention_cases': negatives,
            'highlight_accuracy': counts['correct_highlight'] / target if target else None,
            'abstention_accuracy': counts['correct_abstention'] / negatives if negatives else None,
            'abstention_outcomes_by_reason': {reason: dict(count) for reason, count in reasons.items()},
        }
    return {
        'benchmark': benchmark_id, 'outcomes': outcomes,
        'reviewer_agreement': (len(cases) - len(disputed)) / len(cases),
        'adjudicated_cases': len(disputed) if adjudicator else 0,
        'unresolved_cases': 0 if adjudicator else len(disputed),
        'review_complete': bool(adjudicator or not disputed),
        **summarize(outcomes.values()),
        'by_category': {category: summarize(v for v in outcomes.values() if v['category'] == category)
                        for category in sorted({row['category'] for row in cases})},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    fixture = commands.add_parser('fixtures')
    fixture.add_argument('directory', type=Path)
    for name in ('packet', 'predict', 'adjudicate', 'score'):
        command = commands.add_parser(name)
        command.add_argument('manifest', type=Path)
        command.add_argument('output', type=Path)
        if name in ('packet', 'adjudicate'):
            command.add_argument('--reviewer', required=True)
        if name in ('score', 'adjudicate'):
            command.add_argument('--first', type=Path, required=True)
            command.add_argument('--second', type=Path, required=True)
        if name == 'score':
            command.add_argument('--predictions', type=Path, required=True)
            command.add_argument('--adjudicated', type=Path)
    args = parser.parse_args()
    if args.command == 'fixtures':
        fixture_cases(args.directory)
    elif args.command == 'packet':
        packet(args.manifest, args.reviewer, args.output)
    elif args.command == 'predict':
        save_json(args.output, predictions(args.manifest))
    elif args.command == 'adjudicate':
        _, _, left, right = read_pair(args.manifest, args.first, args.second)
        disputed = disagreement_ids(left, right)
        if not disputed:
            raise SystemExit('Reviewers agreed on all cases. No adjudication is needed.')
        if args.reviewer.strip().casefold() in {left['reviewer'].strip().casefold(), right['reviewer'].strip().casefold()}:
            raise ValueError('The adjudicator must be a different reviewer.')
        packet(args.manifest, args.reviewer, args.output, disputed)
    else:
        save_json(args.output, score(args.manifest, args.first, args.second, json.loads(args.predictions.read_text()), args.adjudicated))


if __name__ == '__main__':
    main()
