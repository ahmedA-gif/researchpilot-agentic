from pathlib import Path

import pytest

from evaluation.harness import Dataset, evaluate, retrieval_metrics


def fixture():
    return Dataset.model_validate_json(Path(__file__).with_name('synthetic.json').read_text())


def test_synthetic_fixture_scores_retrieval_and_distinguishes_support():
    result = evaluate(fixture(), k=2)
    assert result['synthetic'] is True
    assert result['configuration']['provider_calls'] == 0
    assert result['retrieval']['lexical']['recall_at_k'] == 1.0
    assert result['retrieval']['paired_question_count'] == 2
    assert result['claims']['citation_location_validity'] == pytest.approx(2 / 3)
    assert result['claims']['quote_match_rate'] == 1.0
    assert result['claims']['support_classification_accuracy'] == pytest.approx(2 / 3)
    # Exact quotations can coexist with a scientifically unsupported claim.
    assert result['claims']['human_support_rates']['supported'] == pytest.approx(1 / 3)
    assert result['claims']['model_assessed_support_rates']['supported'] == pytest.approx(2 / 3)


def test_missing_predictions_are_counted_as_misses_and_duplicates_do_not_inflate():
    dataset = fixture()
    metrics = retrieval_metrics(dataset.questions, {'fixture-question-a': ['fixture-evidence-a', 'fixture-evidence-a']}, 2)
    assert metrics['questions_scored'] == 2
    assert metrics['recall_at_k'] == .25


def test_ablations_cannot_supply_their_own_ground_truth():
    result = evaluate(fixture(), k=2, predictions={'systems': [{'name': 'no-verification', 'variant': 'ablation', 'retrievals': {}, 'claims': [{'id': 'fixture-claim-b', 'statement': 'The retrieval improvement applies to every dataset.', 'evidence_ids': ['fixture-evidence-b'], 'expected_support': 'supported', 'predicted_support': 'supported'}]}]})
    comparison = result['comparisons'][0]
    assert comparison['retrieval']['recall_at_k'] == 0
    assert comparison['claims']['support_classification_accuracy'] == 0


def test_reject_mixed_vector_dimensions():
    payload = fixture().model_dump()
    payload['questions'][0]['query_embedding'] = [1.0, 2.0, 3.0]
    with pytest.raises(ValueError, match='same nonzero dimension'):
        Dataset.model_validate(payload)
