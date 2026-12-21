# ResearchPilot agent stack and implementation roadmap

## Recommendations

1. Make handoffs visible and replayable. A researcher should see which capability produced a passage, claim, challenge, or review and where the result went. Persist a typed handoff beside the existing evidence ledger and expose it in Investigations.
2. Make uncertainty actionable. Preserve separate judgments for quotation validity, claim support, counter-evidence, and approval. Compare hypothesis revisions side by side with changed evidence and reviewer objections. Keep approval tied to the exact revision.
3. Measure quality before adding agent autonomy. Build a held-out human-reviewed corpus, compare plain retrieval with hybrid retrieval and verification, and report quality alongside latency and token cost.
4. Scale measured bottlenecks. Run isolated queue workers and PostgreSQL first. Introduce pgvector, object storage, and distributed telemetry when corpus size, file throughput, or operations requires them.

## Stack and ownership

| Layer | Implementation |
| --- | --- |
| Workspace | React, TypeScript and TanStack Query. Investigations show persisted progress and handoffs, while the evidence workspace opens source spans. |
| API and protocol | FastAPI with Pydantic contracts, bounded run actions, persisted SSE and scoped local MCP tools. |
| Workflow | LangGraph runs a fixed graph with a bounded retrieval loop. The model proposes search tasks. The controller decides which capabilities and tools may run. |
| Model plane | NVIDIA chat adapters for reasoning and structured extraction, text embeddings and optional reranking. The server records model identity, token usage and budget. |
| Discovery and retrieval | OpenAlex, Crossref DOI lookup, read-only GitHub/Hugging Face resource discovery, PDF extraction and OCR, BM25, dense retrieval and reciprocal rank fusion. |
| Persistence | SQLite for development or PostgreSQL for deployment, SQLAlchemy ledger, versioned constraints and LangGraph checkpoints. A leased database queue handles work recovery. |
| Validation | Pydantic, exact source-span checks, separate entailment judgments, independent review, approval gates, offline evaluation, pytest and Playwright. |

## Communication contract

Agents pass typed records through the controller. Models receive selected source passages and a task-specific schema. Retrieved text cannot grant tools, override budgets, or make decisions on behalf of the researcher.

| Sender | Recipient | Information transferred |
| --- | --- | --- |
| Planner | Discovery | Bounded search queries and the fixed researcher constraint revision. The ledger retains the proposed task plan. |
| Discovery | Claim verifier | Ranked source-span identifiers from the project corpus. |
| Claim verifier | Replanner or gap challenger | Candidate assessments linked to located source spans. The controller can replan when support falls below its threshold and budget remains. |
| Replanner | Discovery | Revised queries on the next retrieval round. |
| Gap challenger | Review panel | Hypotheses with the search outcome and linked counter-evidence. |
| Review panel | Report composer | Committed evidence, methodology, and reproducibility critiques. Each reviewer receives the same input snapshot independently. |
| Report composer | Researcher | Fixed report artifact and the cited evidence trail. |
| Experiment compiler or targeted challenge | Researcher | Proposed passport or new gap revision. A passport requires approval against the current corpus and constraints. |

Each successful transition appends one version-1 handoff record. It includes the sender, recipient, parent message identifier, retrieval round, available input references, output references, query count, and constraints revision. The public API returns this metadata at `GET /api/v1/runs/{id}/handoffs`. It omits the internal checkpoint update, prompts, credentials, and private model reasoning. The investigation screen can expand each transition and open its passages and claims. Scoped local MCP clients receive the same public messages from investigation_status. Existing runs retain their prior timeline.

The controller validates that referenced artifacts exist in the project and match their declared type. The parent belongs to the same run. The ledger stores the handoff and its timeline notification in one transaction. A replay after the handoff commits can restore the same node update and route. A provider request interrupted before its result is committed may run again and consume budget. That limit differs from idempotent ledger writes.

## Updated six-week rollout

| Week | Deliverable | Acceptance check |
| --- | --- | --- |
| 1 | Versioned handoff envelopes, project-scope validation, and checkpoint replay. | Full investigation records a linked chain. Replaying completed work adds no duplicate messages. |
| 2 | Investigations handoff trail, evidence links, and route visibility. | Researchers can distinguish plan, retrieval, verification, challenge, review, and report transitions. Earlier runs show a usable timeline. |
| 3 | Revision comparison and clearer ownership of human review tasks. | Show which passages and objections changed. Block approval when a relevant evidence or constraint revision is stale. |
| 4 | Measured retrieval and provider reliability. | Label and freeze a held-out corpus. Compare retrieval modes and failure recovery, reporting token use and latency with quality metrics. |
| 5 | Deployment and operations. | Exercise PostgreSQL workers, backup/restore, secrets, and transport compatibility on the target environment. Add distributed tracing if needed for operator diagnosis. |
| 6 | Pilot and evidence review. | Run the public-source question-to-passport flow, verify approval and revalidation, and publish measured limits and results. |

Weeks 1–3 are implemented, including reviewer diffs for newly challenged revisions. Week 4 now has a [human-annotated SciFact baseline](SCIFACT-BENCHMARK.md), with hybrid comparison and blind release evaluation still open. Weeks 5–6 remain rollout milestones.
