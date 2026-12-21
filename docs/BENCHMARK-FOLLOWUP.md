# Abstention review and production retrieval evaluation

## Five abstentions

The review reused the exact three abstracts from each of the five labeled abstentions. Gold labels were used only to check retrieval and score outcomes after the replay. This is a diagnosis of the public development examples, not a new independent accuracy estimate.

| SciFact ID | Original trace | Replay finding |
| --- | --- | --- |
| 1352 | Labeled source at rank 1; stopped before independent audit | Proposed support passed on replay. The reported quote did not match the annotated rationale. |
| 597 | Labeled source at rank 1; independent audit was called | Stopped earlier on replay because a material part lacked a located quote. |
| 1359 | Labeled source at rank 1; independent audit was called | Audit did not confirm the proposed verdict. The evidence also used a different treatment comparison, so strictness could not be isolated as the cause. |
| 212 | Labeled source at rank 1; independent audit was called | The proposer called the claim supported; the audit read the evidence in the opposite direction. This is a disagreement in verdict direction. |
| 516 | Labeled source at rank 1; stopped before independent audit | On replay the verifier located explicit counter-evidence and matched a complete annotated rationale. |

**Diagnosis:** Zero retrieval misses among the five cases. The original trace shows two stopped before audit and three reached audit. The replay confirms variability and flags a proposer–auditor disagreement rather than demonstrating that the audit is generally too strict. The verifier policy and retrieval defaults remain in place. New claims expose the stopping gate in their recorded assessment. [Raw replay diagnostics](../evaluation/scifact-abstention-review.json)

## Production NVIDIA corpus benchmark

The runner uses ResearchPilot's configured hosted embedding model. The corpus and 188 labeled queries are the same checksum-pinned SciFact inputs used by the MiniLM comparison. It records requests, provider-reported tokens, indexing time, and individual query latency. BM25 searches every abstract. If NVIDIA declines to embed a passage through content screening, the passage remains available to lexical retrieval and contributes no dense rank. The dense and hybrid results still use the same labeled queries and recall denominators.

```sh
# Run in an environment with the app dependencies and NumPy.
uv run --with numpy python -m evaluation.nvidia_corpus /tmp/scifact-data.tar.gz \
  --cache /tmp/researchpilot-nvidia-scifact/vectors.sqlite3 \
  --output evaluation/scifact-nvidia-results.json
```

The cache is keyed by the corpus checksum, endpoint, and model. Re-running reuses committed vectors and recorded screening decisions. The default cap is 190 HTTP requests including probes and retries. An incomplete run reports coverage and leaves recall unset. The hosted benchmark batches calls. The current app indexer sends one passage per request, so benchmark indexing times describe the batch run. Add `--app-timing` with a different output path to load the saved vectors into temporary SQLite storage and measure the app's BM25 and hybrid query paths without additional hosted requests.

| Strategy | MiniLM comparison | Hosted NVIDIA comparison |
| --- | ---: | ---: |
| BM25 | 91.18% | 91.18% |
| Exact dense | 91.97% | 96.70% |
| Hybrid reciprocal-rank fusion | 92.39% | 93.72% |

Values are macro Recall@10 across 188 evidence-labeled queries. NVIDIA dense recovered gold evidence outside the BM25 top 20 for 13 queries. The hosted index contains 5,182 embeddings for 5,183 abstracts. The remaining abstract is searchable with BM25 and was not labeled as gold evidence for any of these queries. This public development split favors exact dense, while the production default still needs validation across held-out topics. [Hosted benchmark results](../evaluation/scifact-nvidia-results.json) · [MiniLM comparison](../evaluation/scifact-full-corpus-results.json)

The hosted passage indexing runs took 579.0 seconds in total, including resumed batches. The runner made 215 requests across indexing, query encoding, retries, and latency probes. NVIDIA reported 1,572,922 tokens across 204 responses. A separate 16-request diagnostic isolated the screened passage and did not capture token usage. Ten single-query embedding probes had a median of 0.874 seconds. The production indexer would schedule 5,183 passage requests for this corpus before retries. Monetary charges were unavailable.

On the same ten queries, the app's ranking function took a median **5.60 seconds for BM25** and **7.46 seconds for hybrid with the query vector already available**. Adding the separately timed NVIDIA embedding call per query gives a paired median of **8.28 seconds**. Both rankings read from the same 219 MiB SQLite copy of the full indexed corpus. These local timings include database reads and ranking, with HTTP handling and deployment overhead outside the measurement. [App retrieval timings](../evaluation/scifact-nvidia-app-timing.json)

## Real-paper PDF benchmark and adjudication

The current packets cover nine cases, with three cases each for **multi-column pages, tables, and archival scans**. The multi-column and table pages come from [Wadden et al.](https://aclanthology.org/2020.emnlp-main.609/) and [Roy et al.](https://aclanthology.org/2024.findings-emnlp.622/). The scan pages come from [NASA's archival memorandum](https://ntrs.nasa.gov/citations/19980237100). The NASA excerpts preserve the scanned image and omit the supplied OCR layer so the local pipeline has to locate the words itself. Source PDF checksums and original page numbers are pinned in the [case manifest](../output/pdf/real-benchmark/cases.json).

Give [Reviewer A](../output/pdf/reviewer-A.html) and [Reviewer B](../output/pdf/reviewer-B.html) to different reviewers. Both packets omit detector predictions and the other reviewer's marks. Each reviewer downloads a JSON file after annotating every case. If they disagree, create a third, independent packet containing only the disputed cases:

```sh
uv run python -m evaluation.pdf_blind adjudicate output/pdf/real-benchmark/cases.json /tmp/adjudicator.html \
  --first /path/to/reviewer-a.json --second /path/to/reviewer-b.json --reviewer adjudicator-c
uv run python -m evaluation.pdf_blind score output/pdf/real-benchmark/cases.json /tmp/real-pdf-scores.json \
  --first /path/to/reviewer-a.json --second /path/to/reviewer-b.json \
  --predictions evaluation/real-pdf-overlay-predictions.json \
  --adjudicated /path/to/adjudicator.json
```

The third packet omits the earlier answers. Scoring reports initial reviewer agreement, adjudicated counts, highlight accuracy and abstention accuracy separately by layout. Without adjudication, disputed cases stay out of the accuracy denominators and are counted separately. The app predictions are frozen. Human scores and release thresholds remain pending.

## Next decisions

1. Collect independent annotations before setting PDF release limits. Expand each layout stratum with unrelated papers and reserve another set for release verification.
2. For claims where the audit detects an opposite result, measure a separate opposition-check branch on unseen cases before letting the audit change a verdict. Report false promotions and abstention together.
3. Compare retrieval on unseen domains under matching latency and cost budgets. Pilot background batches, verify their scores against single-item calls and preserve lexical availability for passages without embeddings.
