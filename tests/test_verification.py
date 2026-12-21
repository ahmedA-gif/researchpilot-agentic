from unittest.mock import Mock

from backend.verification import ClaimJudgment, OppositionCheck, verify_claim


def test_unlocated_counterstatement_abstains():
    ask = Mock(
        return_value=ClaimJudgment(
            verdict="contradicted",
            quote="The treatment lowered the score.",
            explanation="A decrease.",
        )
    )
    result = verify_claim(ask, "The intervention improves scores.", "The score was not reported.", "span")
    assert result.status == "insufficient" and not result.quote
    assert ask.call_count == 1


def test_scope_mismatch_is_not_contradiction_even_with_real_quote():
    quote = "In the control group, scores decreased."
    ask = Mock(
        side_effect=[
            ClaimJudgment(verdict="contradicted", quote=quote, explanation="Scores decreased."),
            OppositionCheck(direct_conflict=False, explanation="The claim concerns the treatment group."),
        ]
    )
    result = verify_claim(ask, "Treatment improved scores.", quote, "span")
    assert result.status == "insufficient" and not result.quote
    assert ask.call_args.kwargs["strong"] is True


def test_confirmed_conflict_retains_exact_passage():
    quote = "In this trial, treatment reduced accuracy."
    ask = Mock(
        side_effect=[
            ClaimJudgment(verdict="contradicted", quote=quote, explanation="Accuracy decreased."),
            OppositionCheck(direct_conflict=True, explanation="Same trial, opposite accuracy effect."),
        ]
    )
    assert verify_claim(ask, "In this trial, treatment improved accuracy.", quote, "span").quote == quote


def test_confirmation_budget_is_fail_closed():
    quote = "In this trial, treatment reduced accuracy."
    ask = Mock(return_value=ClaimJudgment(verdict="contradicted", quote=quote, explanation="Accuracy decreased."))
    result = verify_claim(ask, "Same trial improved accuracy.", quote, "span", can_confirm=lambda: False)
    assert result.status == "insufficient"
    assert ask.call_count == 1


def test_full_coverage_can_combine_two_located_sources():
    from backend.verification import CoverageAudit, CoverageJudgment, verify_sources

    ask = Mock(
        side_effect=[
            CoverageJudgment(
                parts=[
                    {
                        "part": "Accuracy increased",
                        "status": "supported",
                        "witnesses": [
                            {"evidence_id": "results", "quote": "Accuracy increased by two percentage points."},
                        ],
                    },
                    {
                        "part": "A fixed budget applied",
                        "status": "supported",
                        "witnesses": [
                            {"evidence_id": "method", "quote": "Both groups used a fixed budget."},
                        ],
                    },
                ],
                explanation="Both assertions have exact evidence.",
            ),
            CoverageAudit(outcome="complete", explanation="Both excerpts describe the same study."),
        ]
    )
    result = verify_sources(
        ask,
        "Accuracy increased under a fixed budget.",
        {
            "results": "Accuracy increased by two percentage points.",
            "method": "Both groups used a fixed budget.",
        },
    )
    assert result.status == "supported"
    assert [p.witnesses[0].evidence_id for p in result.parts] == ["results", "method"]
    assert ask.call_count == 2


def test_partial_coverage_and_unknown_source_cannot_be_promoted():
    from backend.verification import CoverageJudgment, verify_sources

    ask = Mock(
        return_value=CoverageJudgment(
            parts=[
                {
                    "part": "Accuracy improved on all tests",
                    "status": "supported",
                    "witnesses": [{"evidence_id": "unknown", "quote": "Accuracy improved."}],
                },
            ],
            explanation="An unrecognized source.",
        )
    )
    result = verify_sources(ask, "Accuracy improved on all tests.", {"verified": "Accuracy improved."})
    assert result.status == "insufficient"
    assert result.parts[0].status == "missing"
    assert ask.call_count == 1


def test_pdf_typography_recovery_preserves_original_for_audit():
    from backend.verification import CoverageAudit, CoverageJudgment, source_quote, verify_sources

    source = "The scien-\ntiﬁc study reported 12.5% accuracy."
    proposed = "The scientific study reported 12.5% accuracy."
    assert source_quote(source, proposed) == source
    mixed = "Expert-\nwritten scien-\ntiﬁc claims"
    assert source_quote(mixed, "Expert-written scientific claims") == mixed
    assert not source_quote(source, proposed.replace("12.5", "12.6"))
    assert not source_quote(source + "\n" + source, proposed)
    assert not source_quote("The study was un-related.", "The study was unrelated.")
    assert not source_quote("Result: 1-\n2", "Result: 12")
    assert not source_quote("ﬁ", "f")
    ask = Mock(
        side_effect=[
            CoverageJudgment(
                parts=[
                    {"part": "accuracy", "status": "supported", "witnesses": [{"evidence_id": "a", "quote": proposed}]}
                ],
                explanation="Reported accuracy",
            ),
            CoverageAudit(outcome="complete", explanation="Quote covers the claim"),
        ]
    )
    result = verify_sources(ask, proposed, {"a": source})
    assert result.status == "supported"
    assert result.parts[0].witnesses[0].quote == source
    assert ask.call_args.args[1]["located_parts"][0]["witnesses"][0]["quote"] == source
