import pytest

from backend.verification import CoverageAudit, CoverageJudgment, OppositeVerdictCheck, verify_sources


@pytest.mark.parametrize(('enabled', 'same_scope', 'quote', 'expected'), [
    (False, True, 'The outcome decreased.', 'audit_rejected'),
    (True, False, 'The outcome decreased.', 'opposition_unconfirmed'),
    (True, True, 'A quotation that does not occur.', 'opposition_unconfirmed'),
    (True, True, 'The outcome decreased.', 'opposition_confirmed'),
])
def test_opposition_requires_opt_in_scope_and_exact_evidence(enabled, same_scope, quote, expected):
    calls = []

    def ask(instruction, context, schema, strong=False):
        calls.append(schema)
        if schema is CoverageJudgment:
            return schema(parts=[{'part': 'The outcome increased', 'status': 'supported',
                                  'witnesses': [{'evidence_id': 'source', 'quote': 'The outcome decreased.'}]}], explanation='Proposal')
        if schema is CoverageAudit:
            return schema(outcome='direct_conflict', explanation='Audit')
        assert strong and 'located_parts' not in context
        return schema(direct_conflict=True, same_scope=same_scope, explanation='Independent check',
                      witnesses=[{'evidence_id': 'source', 'quote': quote}])

    result = verify_sources(ask, 'The outcome increased.', {'source': 'The outcome decreased.'}, check_opposite=enabled)
    assert result.gate == expected
    assert result.status == ('contradicted' if expected == 'opposition_confirmed' else 'insufficient')
    assert (OppositeVerdictCheck in calls) == enabled
