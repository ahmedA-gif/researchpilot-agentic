import hashlib
import json

from evaluation.pdf_blind import blind_id, box_match, identity, score


def box(x):
    return {'left': x, 'top': .2, 'width': .15, 'height': .06}


def test_line_matching_requires_one_to_one_boxes():
    assert box_match([box(.2), box(.4)], [box(.4), box(.2)])
    assert not box_match([box(.2), box(.4)], [box(.2), box(.2)])
    assert not box_match([box(.2)], [box(.2), box(.4)])


def test_blind_scores_separate_abstention_and_disagreement(tmp_path):
    paper = tmp_path / 'source.pdf'
    paper.write_bytes(b'frozen fixture')
    checksum = hashlib.sha256(paper.read_bytes()).hexdigest()
    manifest = tmp_path / 'cases.json'
    manifest.write_text(json.dumps([{'id': case, 'category': 'scan', 'source': paper.name,
                                     'sha256': checksum} for case in ('one', 'two', 'three')]))
    benchmark = identity(manifest)
    a, b = (tmp_path / filename for filename in ('a.json', 'b.json'))
    mark = {'decision': 'mark', 'boxes': [box(.2)]}
    abstain = {'decision': 'abstain', 'boxes': []}
    for path, last in [(a, mark), (b, abstain)]:
        path.write_text(json.dumps({'benchmark': benchmark, 'reviewer': path.stem, 'responses': {
            blind_id(benchmark, path.stem, case): response
            for case, response in {'one': mark, 'two': abstain, 'three': last}.items()
        }}))
    result = score(manifest, a, b, {'benchmark': benchmark, 'cases': {
        'one': [box(.2)], 'two': [], 'three': [],
    }})
    outcomes = {case: row['outcome'] for case, row in result['outcomes'].items()}
    assert outcomes == {'one': 'correct_highlight', 'two': 'correct_abstention', 'three': 'reviewer_disagreement'}


def test_adjudication_uses_third_reviewer_and_scores_categories(tmp_path):
    source = tmp_path / 'paper.pdf'
    source.write_bytes(b'fixture bytes')
    checksum = hashlib.sha256(source.read_bytes()).hexdigest()
    manifest = tmp_path / 'cases.json'
    manifest.write_text(json.dumps([{'id': 'scan-01', 'category': 'scan',
                                     'source': source.name, 'sha256': checksum}]))
    pinned = identity(manifest)
    files = []
    for reviewer, marked in [('first', True), ('second', False), ('third', True)]:
        path = tmp_path / f'{reviewer}.json'
        path.write_text(json.dumps({'benchmark': pinned, 'reviewer': reviewer,
                                    'responses': {blind_id(pinned, reviewer, 'scan-01'): {
                                        'decision': 'mark' if marked else 'abstain',
                                        'boxes': [box(.2)] if marked else [],
                                    }}}))
        files.append(path)
    result = score(manifest, files[0], files[1],
                   {'benchmark': pinned, 'cases': {'scan-01': [box(.2)]}}, files[2])
    assert result['reviewer_agreement'] == 0
    assert result['adjudicated_cases'] == 1
    assert result['review_complete']
    assert result['by_category']['scan']['highlight_accuracy'] == 1


def test_different_abstention_reasons_are_adjudicated(tmp_path):
    paper = tmp_path / 'page.pdf'
    paper.write_bytes(b'frozen')
    manifest = tmp_path / 'cases.json'
    manifest.write_text(json.dumps([{'id': 'one', 'category': 'table', 'source': paper.name,
                                     'sha256': hashlib.sha256(paper.read_bytes()).hexdigest()}]))
    benchmark = identity(manifest)
    files = []
    for reviewer, reason in [('first', 'missing'), ('second', 'ambiguous'), ('third', 'ambiguous')]:
        path = tmp_path / f'{reviewer}.json'
        path.write_text(json.dumps({'benchmark': benchmark, 'reviewer': reviewer, 'responses': {
            blind_id(benchmark, reviewer, 'one'): {'decision': 'abstain', 'reason': reason, 'boxes': []},
        }}))
        files.append(path)
    predicted = {'benchmark': benchmark, 'cases': {'one': [box(.2)]}}
    assert not score(manifest, *files[:2], predicted)['review_complete']
    finalized = score(manifest, *files[:2], predicted, files[2])
    assert finalized['review_complete'] and finalized['unresolved_cases'] == 0
    assert finalized['by_category']['table']['abstention_outcomes_by_reason'] == {'ambiguous': {'false_highlight': 1}}
