# Held-out retrieval, verifier disagreement, and PDF review

## Retrieval on two new topics

The held-out evaluation uses the complete public CISI information-science and Cranfield aeronautics collections from the University of Glasgow. Each strategy sees the same title and abstract text and uses the published relevance judgments. CISI uses every query with judgments. Cranfield uses the ordinal query IDs from the judgment file and counts grades 1 through 4 as relevant. Documents with an empty title and abstract cannot be ranked by any of the three strategies. Relevant-document denominators remain as published. [CISI collection](https://ir.dcs.gla.ac.uk/resources/test_collections/cisi/) · [Cranfield collection](https://ir.dcs.gla.ac.uk/resources/test_collections/cran/)

The independent benchmark runs BM25, exact NVIDIA dense retrieval, and hybrid reciprocal-rank fusion. Each collection uses a checksum-pinned archive and a persistent cache keyed by model and dataset. Timing compares the application’s BM25 and hybrid paths with a dense-only implementation on a disposable SQLite copy. The study alternates full ORM row loads with a version that projects out the embedding column. Their paired difference estimates how much time SQLite reads, JSON decoding, and materializing vector values add. The app timings exclude HTTP request handling and separately record the hosted query embedding call. The nearest-rank p95 comes from 12 probes per topic and should be treated as a directional result.

| Topic | Judged queries | BM25 Recall@10 | Dense Recall@10 | Hybrid Recall@10 | BM25 p95 | Dense p95 with embedding | Hybrid p95 with embedding | Median vector-loading overhead |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CISI information science | 76 | 7.96% | 16.23% | 13.59% | 2.04 s | 4.62 s | 5.35 s | 1.16 s |
| Cranfield aeronautics | 225 | 38.31% | 46.33% | 44.98% | 2.99 s | 3.67 s | 3.86 s | 1.02 s |

The p95 columns that include embeddings sum separately timed ranking and hosted calls per query. The median paired share of BM25 time attributable to vector materialization was approximately 80% for CISI and 69% for Cranfield. Both runs timed the BM25 route on a corpus that already held vectors. Two Cranfield records had no title or abstract. One judged query labels an empty record as relevant. Its denominator is preserved. Dense improved absolute Recall@10 by 8.27 and 8.02 percentage points on the two topics. The live retrieval default remains unchanged. [CISI results](../evaluation/topic-cisi-results.json) · [Cranfield results](../evaluation/topic-cran-results.json)

```sh
uv run --with numpy python -m evaluation.topic_retrieval cisi /tmp/cisi.tar.gz \
  --cache /tmp/topic-index.sqlite3 --output /tmp/topic-cisi-results.json
uv run --with numpy python -m evaluation.topic_retrieval cran /tmp/cran.tar.gz \
  --cache /tmp/topic-index.sqlite3 --output /tmp/topic-cran-results.json
```

## Opposite-verdict experiment

The experiment runs only when the proposer finds full support and the independent auditor finds direct contradiction. A third call gets the original claim and sources without the earlier verdicts. A candidate contradiction still requires a scope match, a direct conflict, and exact evidence tied to a supplied source. The check only promotes an abstention to contradiction. It is opt-in at the verifier call site. The production workflow uses its existing behavior.

On 30 SciFact claims that exclude all 35 prior verification IDs found in the saved reports, the extra check triggered four times. It abstained twice and promoted two contradictions. Both promoted verdicts match the gold direction, while neither citation covered a complete annotated rationale. This experiment provides no evidence of a complete citation recovery on the held-out set. It supplies one document per claim to isolate verification from retrieval. Four held-out triggers give a small denominator for estimating false promotions.

The two development disagreements were replayed separately on their frozen top-three passages. The first attempt returned a provider error on one case. On retry, case 212 triggered the extra check and still abstained. Case 1359 received a contradiction from the baseline and did not trigger the extra check. [Raw experiment results](../evaluation/opposition-results.json)

## Expanded PDF benchmark

The new tranche brings the set to 21 cases from six publications, seven each for archival scans, tables, and multi-column pages. Each layout adds two intended unique matches and two intended ambiguous matches. Those intents are in the case manifest for benchmark maintainers and hidden from reviewer packets. Newly added pages come from [LitSearch](https://aclanthology.org/2024.emnlp-main.840/), [the study of interpretability’s influence in NLP](https://aclanthology.org/2024.emnlp-main.181/), and [NASA’s review of photography of the Earth](https://ntrs.nasa.gov/citations/19650002600).

Assign the [A packet](../output/pdf/expanded-benchmark/reviewer-A.html) and [B packet](../output/pdf/expanded-benchmark/reviewer-B.html) to separate reviewers. They draw line rectangles or record a reason for abstaining. A third reviewer receives cases where the first two disagree on the decision, geometry, or stated abstention reason. [Frozen manifest](../output/pdf/expanded-benchmark/cases.json) · [Frozen model overlays](../evaluation/expanded-pdf-overlay-predictions.json)

```sh
manifest=output/pdf/expanded-benchmark/cases.json
uv run python -m evaluation.pdf_blind adjudicate "$manifest" /tmp/adjudicator.html \
  --first /path/to/reviewer-a.json --second /path/to/reviewer-b.json --reviewer expanded-c
uv run python -m evaluation.pdf_blind score "$manifest" /tmp/pdf-scores.json \
  --first /path/to/reviewer-a.json --second /path/to/reviewer-b.json \
  --predictions evaluation/expanded-pdf-overlay-predictions.json \
  --adjudicated /path/to/adjudicator.json
```

When the first two reviewers agree on every case, run `score` without `--adjudicated`. The report records whether review is complete and counts unresolved cases. It reports highlight accuracy and abstention accuracy by layout, with false-highlight counts broken down by abstention reason. Human scores and release thresholds are pending reviewer submissions.

The detector highlighted all six added candidate unique matches and withheld a highlight on all six added candidate ambiguities. These counts compare frozen predictions with authoring intent. Independent human review determines accuracy.

## Next decisions

1. Make lexical reads project out embedding JSON in a measured change. Evaluate a reusable vector index against JSON-backed exact search with the same relevance judgments. Check cold starts and stale-index invalidation.
2. Add more proposer–auditor disagreements with deliberate comparator, population, and time-window shifts. Compare the extra call’s effect on correct citations and erroneous contradictions under an equal call budget.
3. Collect independent PDF responses and estimate uncertainty by layout and publication. Keep a second frozen release set before calibrating false-highlight and missed-highlight limits.
