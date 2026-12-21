from evaluation.scifact_ablation import frozen_cases, score_saved_report


def test_locked_selection_excludes_previous_verification_examples():
    cases = [{'id': i, 'claim': f'Claim {i}'} for i in range(20)]
    selected = frozen_cases(cases, {0, 1, 2}, 5)
    assert len(selected) == 5
    assert not {row['id'] for row in selected} & {0, 1, 2}
    assert frozen_cases(list(reversed(cases)), {0, 1, 2}, 5) == selected


def test_report_measurement_requires_human_labeled_document_and_exact_rationale():
    corpus = [{'doc_id': 7, 'title': 'Study', 'abstract': ['Scores improved.']}]
    claims = [{'id': 1, 'claim': 'Scores improved', 'evidence': {
        '7': [{'label': 'SUPPORT', 'sentences': [0]}],
    }}]
    result = score_saved_report({'trials': [{
        'claim_id': 1,
        'rankings': {mode: ['7'] for mode in ('bm25', 'hybrid', 'reranked')},
        'citation': {'document_id': '7', 'status': 'supported', 'citation_span': [0, 16]},
    }]}, corpus, claims)
    assert result['end_to_end'] == {'matched_label_and_full_rationale': 1}
    assert result['report_assembly']['emitted_with_human_labeled_supporting_document'] == 1
    assert 'citation_quote' not in result['trials'][0]['citation']
