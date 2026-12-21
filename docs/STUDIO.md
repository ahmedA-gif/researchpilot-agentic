# ResearchPilot pilot validation

## How to run a research project

1. Create a workspace. Add PDFs or import papers in Research Library. Use Search inside papers to see matching passages and query latency. Keyword retrieval runs locally. Semantic and hybrid modes require indexed passages and send uncached queries to NVIDIA. An investigation incrementally indexes the corpus. The existing `python -m backend.embedding_index PROJECT_ID` command can also populate it.
2. Save approved preferences in Research Twin and set project constraints. Run an investigation or start one from a filtered Knowledge Map cluster. Inspect handoffs and the supporting sources in Investigations.
3. In Intelligent Reader, select an excerpt in the extracted text, save a note or compare a second paper. Select Contradictions to test whether differences in experimental conditions could explain opposing outcomes. A located quote establishes that the words exist. A supported claim also has a coverage check and a separate audit.
4. Run Novelty Analysis on a proposed contribution. This action sends the query to OpenAlex and imports up to eight results. Imports can invalidate earlier approvals. Literature Monitor checks up to 20 recent results per scan, flags possible matches by term overlap and retains history. The owner chooses which papers to import and when to request an impact assessment.
5. Challenge and approve a gap, compile a passport and open Experiments. Validate a numeric series and window sizes, inspect the saved configuration, explicitly approve it and run the comparison. The ZIP contains inputs, runner, passport, execution approval and output. Reproduce with `python -I -B experiment_runner.py < trial.json` on a Unix host.
6. Prepare a draft in Manuscripts, inspect linked evidence and request a simulated Peer Review. Export a revision and save the bibliography beside the TeX file as `references.bib`. Citation markers in owner-edited text do not establish support.
7. For team review use an authenticated HTTPS deployment. Invite a member in Research Team, share a collection and create a review request. Deliver the private link yourself. Review submissions remain hidden from other guests until owner resolution. Anyone holding a link has its role until revocation or expiry after 30 days. Shared papers expose metadata and public URLs. Uploaded files stay with the owner. No emails are sent.

## Implementation by workstream

| Week | Delivered | Scope and limits |
| --- | --- | --- |
| 1 | BM25 and normalized vector caches, stored query vectors, selectable retrieval, latency records and durable handoffs | Exact dense ranking still reads stored vector data. Large corpora need separate load tests. |
| 2 | Up to three verification passages, rationale coverage, quote and source checks before report generation, independent audit of direct conflicts | Model assessments require review. A changed population, comparator or outcome can cause abstention. |
| 3 | Prior-art discovery, qualitative originality and feasibility analysis, gap comparison, author, topic and institution filters, citation links and a timeline | Metadata coverage depends on OpenAlex. First occurrence in this library does not prove a topic is globally new. |
| 4 | Opt-in scheduled scans, change reports, user-triggered reassessment and versioned preferences | Worker must be running. One saved monitor per project. Scans can miss papers beyond the result window. |
| 5 | Paired paper reader, page annotations, table extraction, language and mode controls, seven reviewer roles and a meta-reviewer, cited manuscript suggestions | PDF review reads up to 12 initial passages. Manuscript generation checks up to four proposed statements. The three layout choices are generic, without publisher-specific templates. |
| 6 | Owner-approved experiment execution, shared rooms, permissions, independent review, activity ledger, agent simulation and desktop/mobile tests | Fixed CPU-only rolling forecasts against a previous-observation baseline. Resource-limited subprocess, no arbitrary code execution, GPU provisioning or container sandbox. See the hosted deployment notes in the README. |

## Agent behavior and communication

LangGraph coordinates planning, evidence retrieval, coverage checks, bounded replanning, challenges, reviews and report composition. Specialist jobs reuse the queue, lease fencing, model budgets and durable result records. They only activate on request. Reviewers receive the same source snapshot independently. The meta-reviewer receives their committed outputs. A profile affects future runs and does not authorize tools. See [the controller and handoff contract](AGENT-STACK.md).

Handoffs expose artifact IDs, conversation and parent IDs, sender, recipient and performative. FIPA ACL and KQML are inspectable serializations of those messages. Runtime coordination uses local typed records. There is no external ACL broker. The activity log records actions, outputs and audit outcomes. It excludes private model reasoning.

Agent Simulation is a separate seeded binary-vote model. Peers update synchronously, stopping at consensus or the round limit. The sensitivity table varies influence across 50 seeds. Optional held-out initial votes produce an observed rate, calibration gap and Brier score. These measures describe the simulation. They do not validate the scientific agents.

## Acceptance evidence

| Measure | Target | Current evidence |
| --- | --- | --- |
| Cached keyword p95 | < 500 ms | 18.88 ms in the local synthetic probe |
| Cached semantic p95 | < 1 s | 255.57 ms dense and 257.88 ms hybrid in the same probe |
| Exact citation location | ≥ 98% | Pending independent location labels |
| Human-reviewed citation support | ≥ 95% | Pending human assessment of generated citations |
| False PDF highlights | ≤ 1% | Pending independent review and adjudication of the [21-case packet](HELD-OUT-EVALUATION.md) |
| Published provenance | 100% | New report findings require project, document, page, passage, quotation and coverage links. No published cohort was measured. |
| Recovery | ≥ 99% | 100/100 controlled lease expirations after a committed handoff recovered without repeating the capability. Process failures elsewhere and production outages remain untested. |
| Approval | 100% | Tested rejection of missing consent, mismatched digest and revoked approval, plus replay without duplicate execution. No production population was measured. |

The [latency probe](../evaluation/studio-latency-results.json) used 1,500 synthetic passages, 2,048-dimensional vectors, 40 warm queries and one in-memory SQLite client. It excludes HTTP and hosted embedding time. The first dense query took 1.90 seconds. Do not compare these timings directly with the [earlier end-to-end topic experiments](HELD-OUT-EVALUATION.md).

Live smoke runs used two published PDF excerpts in disposable databases. The reader, two-paper comparison, impact analysis, technical and statistical reviewers, meta-reviewer, prior-art analysis and manuscript workflow produced results awaiting researcher review. The initial manuscript attempt withheld all statements. After adjusting the instructions and routing candidate text through independent verification, four passed automated checks. The image endpoint returned HTTP 503. The fallback completed with text and captions and recorded zero images. Visual interpretation remains unvalidated.

### Repeatable checks

```sh
npm run build
uv run pytest -q
npm run test:e2e
uv run python -m evaluation.studio_latency
```

Before release, collect independent judgments on real generated citations, complete the two PDF packets, adjudicate disagreements and rerun with a frozen corpus. Test PostgreSQL, worker termination during provider calls, authenticated invitations over HTTPS and end-to-end tail latency on the intended deployment. Docker was unavailable on the implementation host.
