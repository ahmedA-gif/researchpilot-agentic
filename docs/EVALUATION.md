# Research quality evaluation

The evaluation harness measures the application's retrieval implementation and recorded evidence against explicit annotations. It makes **zero model or connector calls**. The included fixture contains invented passages, hand-written toy vectors, and deliberately wrong claims. Its scores validate the harness; they are not evidence that ResearchPilot meets scientific quality targets.

## Run the software fixture

```sh
uv run python -m evaluation.harness \
  --dataset evaluation/synthetic.json \
  --k 2 \
  --output /tmp/researchpilot-evaluation.json

uv run pytest evaluation/test_harness.py -q
```

The JSON report includes per-question rankings, macro Recall@k, precision@k, hit rate, citation location validity, exact quotation matching, human-labeled support rates, model-assessed support rates, and a support-label confusion matrix. A missing ranking is scored as a miss. Duplicate retrieved identifiers do not inflate recall. Undefined rates are `null`, never fabricated zero or perfect scores.

Lexical retrieval uses the application's BM25 implementation. Hybrid retrieval uses the same exact dense ranking and reciprocal-rank fusion as the pilot. It operates only on compatible, recorded vectors; no embeddings are purchased during evaluation. The paired recall delta compares lexical and hybrid retrieval on the same subset of questions with recorded query vectors. Reranking is not included in this offline comparison and is explicitly recorded as disabled.

## Annotation format

Use `evaluation/synthetic.json` as a structural example. Required top-level fields are `schema_version`, `name`, `synthetic`, `annotation_provenance`, `documents`, `passages`, and `questions`. Scientific datasets must set `synthetic: false` and identify human `labelers` in `annotation_provenance`.

- **Documents:** stable `id`, source `title`, optional `url`, and known `pages` count.
- **Passages:** stable evidence `id`, `document_id`, exact source `text`, `page` (`0` means abstract metadata), character `start`, and optional recorded `embedding`.
- **Questions:** stable `id`, `query`, independently labeled `relevant_evidence_ids`, and optional recorded `query_embedding`.
- **Claims:** stable ledger `id`, `statement`, cited `evidence_ids`, optional exact `quote`, human `expected_support`, and optional `predicted_support`.
- **Embedding identity:** one `embedding_model` for all vectors; vectors must have consistent dimensions and finite values.

Support labels are `supported`, `contradicted`, or `insufficient`. A resolvable citation or verbatim quote does not establish entailment. Citation location validity checks recorded document/evidence relationships, character-span lengths, and known page bounds. It does not independently refetch publisher documents or verify that source content has remained unchanged. Report that limitation with results.

## Evaluate an existing research project

Annotate the project's actual evidence and claim IDs, then use the project database as the corpus:

```sh
uv run python -m evaluation.harness \
  --dataset evaluation/your-reviewed-dataset.json \
  --project-id PROJECT_ID \
  --k 10 \
  --output /tmp/researchpilot-project-evaluation.json
```

This reads the configured local database. Claims come from the project ledger and join human labels by claim ID. Unlabeled ledger claims stay out of human support-rate denominators. Missing annotated evidence identifiers stop evaluation.

## Baselines and ablations

Generate and freeze outputs separately, using identical questions, corpus snapshots, and declared resource ceilings. Supply them with `--predictions saved-predictions.json`. The harness only scores the supplied outputs.

```json
{
  "systems": [
    {
      "name": "ResearchPilot without counter-search",
      "variant": "no_counter_search",
      "configuration": {"model": "record-exact-model-id", "max_tokens": 200000},
      "retrievals": {"question-1": ["evidence-1", "evidence-2"]},
      "claims": [
        {
          "id": "claim-1",
          "statement": "Saved system output",
          "evidence_ids": ["evidence-1"],
          "predicted_support": "supported"
        }
      ]
    }
  ]
}
```

Compare direct generation, ordinary RAG, full ResearchPilot, no counter-search, and no independent review. The human annotation file supplies ground truth; a system's `expected_support` field is ignored. Record actual latency, token counts, tool calls, model IDs, prompt versions, corpus hashes, and failures alongside saved outputs. Direct-generation outputs without retrieval should be evaluated on claim support; their missing retrievals are explicitly scored as zero recall rather than excluded.

## Build the scientific evaluation set

1. Select 40 accessible papers across two related research topics. Store document hashes and acquisition dates; preserve rights and access restrictions.
2. Write 60 questions before tuning prompts. Include exact lookup, cross-paper synthesis, conflicting results, methodology, and limitations. For each, label all known relevant evidence spans, not only the first retrieved result.
3. Sample 100 factual claims from held-out outputs and annotate source entailment. Record the sampling seed, annotator identities, disagreements, and adjudication. Annotators should not see system names.
4. Prepare 20 proposed gaps, including existing work that deliberately invalidates some candidates. Review each counter-search and coverage limitation. Gap novelty cannot be established from a finite corpus alone.
5. Reserve a held-out subset that is not used for prompt or threshold tuning. Freeze the dataset version before final comparisons.
6. Run all systems against the same frozen sources and budgets. Report per-question outcomes, label coverage, confidence intervals, and failure examples alongside averages. A 10-scenario demonstration is a functional acceptance test, not a statistically strong success-rate estimate.

The harness does not label evidence for you, fabricate missing predictions, or claim that the planned Recall@10, citation, or claim-support targets have been achieved. Those claims require the reviewed dataset and recorded experimental results.
