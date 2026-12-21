"""Freeze local page excerpts from public research publications for blind annotation."""
import argparse
from pathlib import Path
import hashlib

import pymupdf

from .pdf_blind import save_json

PAPERS = {
    'scifact': 'https://aclanthology.org/2020.emnlp-main.609/',
    'retrieve': 'https://aclanthology.org/2024.findings-emnlp.622/',
    'nasa': 'https://ntrs.nasa.gov/citations/19980237100',
}
EXPANDED_PAPERS = {
    'litsearch': 'https://aclanthology.org/2024.emnlp-main.840/',
    'citationgraph': 'https://aclanthology.org/2024.emnlp-main.181/',
    'earth-photo': 'https://ntrs.nasa.gov/citations/19650002600',
}
ITEMS = [
    ('columns-01', 'multi-column', 'scifact', 1, 'We develop baseline models'),
    ('columns-02', 'multi-column', 'retrieve', 1, 'and How to Respond in Conversational QA'),
    ('columns-03', 'multi-column', 'retrieve', 8, 'disabling the rewriting functionality improves accuracy on every dataset'),
    ('table-01', 'table', 'scifact', 5, 'Cited abstracts per claim'),
    ('table-02', 'table', 'scifact', 7, 'Oracle rationale'),
    ('table-03', 'table', 'retrieve', 6, 'Ret. w/o P.'),
    ('scan-01', 'archival scan', 'nasa', 4, 'noise generation without'),
    ('scan-02', 'archival scan', 'nasa', 5, 'plane water surface can excite'),
    ('scan-03', 'archival scan', 'nasa', 5, 'laboratory measurements of a superconducting circuit'),
]
ADDITIONS = [
    ('columns-04', 'multi-column', 'citationgraph', 2, 'ten lacks actionable insights', 'unique_candidate'),
    ('columns-05', 'multi-column', 'citationgraph', 7, 'examples of work that has directly influenced', 'unique_candidate'),
    ('columns-06', 'multi-column', 'citationgraph', 5, 'progress in NLP', 'ambiguous_candidate'),
    ('columns-07', 'multi-column', 'litsearch', 7, 'performance improvement from', 'ambiguous_candidate'),
    ('table-04', 'table', 'litsearch', 5, '92.4', 'unique_candidate'),
    ('table-05', 'table', 'litsearch', 7, 'GTR-T5-large', 'unique_candidate'),
    ('table-06', 'table', 'litsearch', 7, '39.4', 'ambiguous_candidate'),
    ('table-07', 'table', 'litsearch', 5, 'GPT-4o one-hop (w/', 'ambiguous_candidate'),
    ('scan-04', 'archival scan', 'earth-photo', 3, 'which are among the most useful for terrain analysis', 'unique_candidate'),
    ('scan-05', 'archival scan', 'earth-photo', 5, 'several thousand photographs', 'unique_candidate'),
    ('scan-06', 'archival scan', 'earth-photo', 3, 'have been taken', 'ambiguous_candidate'),
    ('scan-07', 'archival scan', 'earth-photo', 5, 'of the earth', 'ambiguous_candidate'),
]


def freeze(source_dir, target_dir, expanded=False):
    target_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    papers = PAPERS | EXPANDED_PAPERS if expanded else PAPERS
    cases = [(*item, None) for item in ITEMS] + (ADDITIONS if expanded else [])
    originals = {paper: source_dir / f'{paper}.pdf' for paper in papers}
    checksums = {paper: hashlib.sha256(path.read_bytes()).hexdigest() for paper, path in originals.items()}
    frozen = set()
    for cid, category, paper, page_number, quote, design in cases:
        relative = f'{paper}-p{page_number}.pdf'
        path = target_dir / relative
        if relative not in frozen:
            with pymupdf.open(originals[paper]) as original, pymupdf.open() as excerpt:
                source_page = original[page_number - 1]
                if category == 'archival scan':
                    # Preserve the scan and exercise the app's OCR without the supplied text layer.
                    image = source_page.get_pixmap(matrix=pymupdf.Matrix(1.7, 1.7), alpha=False)
                    blank = excerpt.new_page(width=source_page.rect.width, height=source_page.rect.height)
                    blank.insert_image(blank.rect, pixmap=image)
                else:
                    excerpt.insert_pdf(original, from_page=page_number - 1, to_page=page_number - 1)
                excerpt.save(path, deflate=True, garbage=4, no_new_id=True)
            frozen.add(relative)
        manifest.append({
            'id': cid, 'category': category, 'source': relative, 'page': 1,
            'publication': papers[paper], 'original_page': page_number, 'original_sha256': checksums[paper], 'quote': quote,
        })
        if design:
            manifest[-1]['design_intent'] = design
    for row in manifest:
        row['sha256'] = hashlib.sha256((target_dir / row['source']).read_bytes()).hexdigest()
    save_json(target_dir / 'cases.json', manifest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sources', type=Path, help='Directory with the source publications saved under their benchmark names.')
    parser.add_argument('output', type=Path)
    parser.add_argument('--expanded', action='store_true', help='Include the second tranche of real-paper cases.')
    args = parser.parse_args()
    freeze(args.sources, args.output, args.expanded)
