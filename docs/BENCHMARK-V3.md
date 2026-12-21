# Multi-source verification and blind PDF evaluation

## Production changes

Each extracted claim carries an anchor passage. The verifier can inspect the anchor and up to two nearby passages in one structured call. The selector uses lexical relevance within the retrieved set and prefers different source documents when available. A second model call independently checks coverage of the original claim, including conditions, populations, comparisons and numeric bounds. The controller validates the source IDs and exact quotations before the audit. A missing part, incompatible source scope or unavailable audit keeps the claim out of the report's supported findings.

Approved findings carry all the quoted passages and their individual document and page references. The evidence inspector opens each source, shows the covered parts of the claim, and lets the reader select among multiple quotations in one passage. The PDF preview uses the selected quotation.

The embedding cache grows across the whole project, including passages outside the current lexical results. Each vector is committed as soon as it returns so later runs can reuse it. Vectors from different model IDs or dimensions are kept separate during ranking. The library shows the number of indexed passages.

Run the resumable background-style indexing command in a separate terminal. Each invocation stops at the supplied call cap and continues from saved vectors on the next invocation:

```sh
uv run python -m backend.embedding_index PROJECT_ID --max-calls 40
```

The CLI sends project passages to the configured NVIDIA embedding endpoint. Use an appropriate workspace and provider configuration for those sources. The cache is local to the project database. A production job queue and dedicated vector index become useful when a single pilot worker and exact ranking run out of capacity.

## Three-source replay

The live replay used the prior benchmark's same 12 reranked cases. Eight calls were reserved for the already frozen ranking and verification could use up to four calls, including schema repair. The updated verifier saw up to three candidates per case and received no evaluation labels.

| Outcome | Cases |
| --- | ---: |
| Complete gold rationale | 2 |
| Abstained on a labeled case | 5 |
| Decisive with no matching gold rationale on a labeled case | 1 |
| Abstained without a gold document | 3 |
| Decisive without a gold document | 1 |

The stricter rule limited publication of partially supported claims, with lower coverage on the labeled examples. These are public development examples and the frozen replay is too small to compare accuracy confidently. Full data and usage counts are in [the three-source result](../evaluation/scifact-multisource-results.json).

## Full-corpus retrieval

I embedded all 5,183 public SciFact abstracts with the quantized, local [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/e9a7bebe3474e74e8193da1a05abb5b5291dcb6a/onnx) encoder and scored all 188 development queries with labeled evidence. These vectors are a separate evaluation cache, not mixed with the production NVIDIA vectors. Each cache key includes the corpus checksum, model and tokenizer checksums, embedding pipeline and token limit.

| Mode | Macro recall@10 |
| --- | ---: |
| BM25 | 91.18% |
| Full-corpus dense | 91.97% |
| Full-corpus hybrid | 92.39% |

Dense top 10 recovered a labeled abstract outside BM25's top 20 for **12 of the 188 queries**. This establishes the benefit of allowing dense search to enter new candidates on this benchmark; it does not rank the production NVIDIA encoder against MiniLM. [Full result and recovered case IDs](../evaluation/scifact-full-corpus-results.json)

To reproduce, use Python with the project dependencies plus NumPy, ONNX Runtime and Tokenizers. Download the tokenizer and the architecture-appropriate quantized model from the pinned model repository. Run:

```sh
python -m evaluation.dense_corpus /tmp/scifact-data.tar.gz \
  --model /path/to/model.onnx --tokenizer /path/to/tokenizer.json \
  --cache /path/to/local/vector-cache --output /tmp/dense-results.json
```

Initial CPU indexing can take several minutes. The second run loads the persisted vector matrices and verifies the same rankings without re-encoding. The reported benchmark used 256-token truncation.

## Independent PDF reviewer workflow

The real-paper packets supersede the synthetic starter. See the [current benchmark and adjudication workflow](BENCHMARK-FOLLOWUP.md#real-paper-pdf-benchmark-and-adjudication).

## Recommendations

1. Review the five abstentions with a human evaluator. Separate missing evidence, incomplete claim decomposition, and overly strict audit decisions before adjusting any threshold.
2. Compare top-three joint verification with selective escalation for incomplete parts. Keep the same budgets and report complete support, abstention, and erroneous promotion together.
3. Record extraction layout failures by PDF category. Add adjudication and larger samples for OCR, table cells, and mixed reading order instead of pooling them into one accuracy figure.
4. Pair embedding coverage metrics with cache-hit rate, model version checks and latency. Use a held-out corpus to select full-corpus hybrid defaults rather than carrying conclusions from one encoder into another.
