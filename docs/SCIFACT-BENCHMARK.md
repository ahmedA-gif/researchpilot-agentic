# SciFact benchmark

ResearchPilot evaluated retrieval and claim verification on the expert-annotated [SciFact public development split](https://github.com/allenai/scifact). The evaluation used the official archive by checksum, kept its labels out of model prompts, and did not tune the project on these examples before measuring. The dataset is public, so prior exposure during model training is unknown. This run is an internal baseline, separate from the official hidden test evaluation.

| Measurement | Result |
| --- | ---: |
| Full retrieval corpus | 5,183 abstracts |
| Retrieval queries with labeled evidence | 188 |
| BM25 macro recall at 5 | 86.61% |
| BM25 macro recall at 10 | 91.18% |
| BM25 macro recall at 20 | 92.13% |
| Live claim verifier accuracy | 12 / 24 (50.00%) |
| Supported pairs correct | 5 / 8 |
| Contradicted pairs correct | 5 / 8 |
| Insufficient pairs correct | 2 / 8 |

Retrieval indexed one passage per abstract with the production BM25 scorer. The 112 development claims with no labeled evidence document were excluded from retrieval recall. Verification used a seeded sample with eight pairs per class. Supported and contradicted pairs used an annotated rationale. Insufficient pairs used a cited abstract without an annotated rationale for an otherwise unlabeled claim. The live run used Nemotron 3.5 Lightning and counted one provider error as incorrect. Full predictions, token usage, timing, and the confusion matrix are in [the recorded results](../evaluation/scifact-dev-results.json).

These are separate tests. The verifier score uses paired input and does not measure end-to-end quality after retrieval. Retrieval measured lexical BM25 and provides no comparison with NVIDIA dense search or reranking. The sample is small and abstract-based, so results do not establish full-text PDF performance.

## Recommendations and evaluation options

1. **Improve abstention first.** Six of eight insufficient pairs were predicted as contradictions. Test an explicit requirement for a counterstatement before accepting a contradiction, and route uncertain cases to a stronger model or a researcher.
2. **Keep a locked quality gate.** Use separate development cases for future prompt tuning. Measure final candidates on official hidden evaluation or a blind set from the target research domain. Track per-class precision and recall, provider failures, and quote location validity.
3. **Compare retrieval modes under a common budget.** Use the same corpus and query IDs for lexical, hybrid, and reranked search. Record recall, latency, and model usage. Cache the corpus embeddings so repeat benchmarks do not charge for reindexing.
4. **Test the complete chain.** Measure how often a sourced claim survives retrieval, exact quote location, entailment, and report assembly together. Keep separate results for abstracts, PDF pages, and scanned pages.
5. **Make reviews actionable.** Objection diffs currently compare wording by role. Add researcher decisions such as acknowledged, needs follow-up, and resolved, with a reason and supporting evidence.
6. **Improve difficult source localization.** Store OCR word boxes during ingestion to locate scanned lines on the original page. Keep the readable excerpt fallback where the PDF text layer is missing or the same quote appears more than once.

## Reproduce

```sh
curl -fL https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz -o /tmp/scifact-data.tar.gz
uv run python -m evaluation.scifact /tmp/scifact-data.tar.gz --output /tmp/scifact-retrieval.json
# Optional live verifier run. Uses the server-configured NVIDIA API key.
uv run python -m evaluation.scifact /tmp/scifact-data.tar.gz --verify-per-label 8 --output /tmp/scifact-with-verification.json
```

The verification command creates a temporary database and uses public dataset text. It does not enqueue work in the local user workspace. Downloaded corpus text is not stored in this repository.

## Follow-up: shared-budget retrieval and citation evaluation

The follow-up selected 12 fixed cases by hashing the case IDs after excluding all 23 unique claim IDs used in the earlier paired benchmark. The released answer labels were isolated from model inference and used only after trials completed. This is a new, locked set within the **public development split**. Prior model exposure is unknown. An independently blind expert-reviewed or official hidden test is still needed before release.

All three retrieval modes used the same six BM25 candidates and returned three. Hybrid combined the lexical and NVIDIA embedding ranks. Reranked used NVIDIA's reranker on that same candidate pool. Each complete trial was allowed at most 12 model requests and 50,000 tokens, including verification. The comparison reuses the same embeddings across its two neural rankings. Lexical ranking needs no model calls, while neural ranking spends part of the shared allowance.

| Measure | Result |
| --- | ---: |
| BM25 recall@3 | 70.83% |
| Hybrid recall@3 | 83.33% |
| Hybrid plus reranking recall@3 | 95.83% |
| Human-labeled cases used in paired recall | 8 of 12 |
| Top reranked document, correct verdict and gold rationale excerpt | 5 of 8 labeled cases |
| Correct abstentions on cases without a labeled supporting or refuting abstract | 3 of 4 |
| Supporting findings emitted by the report renderer | 5 |
| Emitted findings with a human-labeled supporting document | 4 of 5 |
| Total model requests and recorded tokens | 113 / 69,633 |

The verifier accepted the query claim as the hypothesis to check and used the top reranked abstract. The test checks quote coordinates, the human label, and the same citation formatter used by production reports. This does not evaluate open-ended claim generation, full report content, or corpus-wide dense search. A decisive result without gold evidence counts separately because other abstracts may contain unannotated evidence. The earlier 24 paired judgments and this separate sample have different inputs and cannot establish a before/after accuracy gain.

Run the live comparison with a configured NVIDIA key and reranker:

```sh
uv run python -m evaluation.scifact_ablation /tmp/scifact-data.tar.gz --output /tmp/scifact-ablation.json
```

Recompute scoring offline with the official checksum-pinned archive:

```sh
uv run python -m evaluation.scifact_ablation /tmp/scifact-data.tar.gz \
  --rescore evaluation/scifact-ablation-results.json --output /tmp/scifact-rescored.json
```

The [saved trial data](../evaluation/scifact-ablation-results.json) contains identifiers, rankings, span coordinates, and usage. It does not contain the abstract text.

## Next priorities after the follow-up

1. **Verify multiple candidates.** Top-one verification missed or misjudged some labeled cases despite high recall@3. Compare sequential top-three verification with a one-pass context under the same budget.
2. **Require rationale coverage before promoting a finding.** Several correct verdicts quoted only part of a gold rationale. Show multi-span rationale, distinguish coverage from exact quotation, and route incomplete support to human review.
3. **Cache embeddings for full-corpus retrieval.** Separate indexing cost and online cost, then compare neural retrieval with a candidate pool that can recover documents BM25 missed.
4. **Build a blind PDF benchmark.** Sample documents with tables, multi-column layouts, noisy scans and repeated quotes. Have annotators select boxes and assess line accuracy independently. Track ambiguous and OCR-recovered highlights separately.
5. **Measure confidence and operational reliability.** Include abstention precision, per-label accuracy, provider failure rate, median and tail latency, and cost. Set thresholds on unseen cases before enabling automatic recommendations.
