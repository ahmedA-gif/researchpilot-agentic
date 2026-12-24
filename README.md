# ResearchPilot

[Read the illustrated project report](output/pdf/ResearchPilot.pdf) · [Open the hosted workspace](https://researchpilot-agentic-web.vercel.app)

[Explore the ten Research Studio tools, voice controls and sharing safeguards](docs/RESEARCH-STUDIO.md).

ResearchPilot is a local-first workspace for testing research hypotheses. An investigation saves its search plan, source passages, claim assessments, attempts to find counter-evidence, and independent critiques. Researchers approve a specific hypothesis revision before compiling an experiment passport. New sources can invalidate an approval while the original report stays available.

See the [six-week implementation and validation record](docs/STUDIO.md) for specialist workflows, test results, operating limits and pending release criteria.

## Accounts and assistant

[Getting started, account recovery, migrating older projects and voice commands](docs/ACCOUNTS.md). Create a personal account, save the recovery code and choose **Create a project**. Use **Assistant** for multilingual commands or **Citation check** to find claims that need attention. The illustrated report describes the earlier owner pilot.

## Run locally

Requires Node.js 20+ and Python 3.12 managed by uv. Tesseract is optional for scanned PDF pages.

```sh
npm ci
uv sync --frozen
test -f .env || cp .env.example .env
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, run `npm run dev` and open http://127.0.0.1:5173. Create a project to upload papers, import public literature, set research constraints, and start an investigation. Live runs require a server-side NVIDIA key in `.env`. Source excerpts supplied to live investigations are sent to the configured model provider.

Read the [agent stack and roadmap](docs/AGENT-STACK.md) and the [multi-source, full-corpus and blind PDF benchmark guide](docs/BENCHMARK-V3.md).

The [abstention review, production retrieval benchmark, and real-paper annotation workflow](docs/BENCHMARK-FOLLOWUP.md) detail the current evaluation. New installations start with an empty workspace.

See the [held-out retrieval, opposite-verdict, and expanded PDF benchmarks](docs/HELD-OUT-EVALUATION.md) for the latest evaluation.

## Operating model

- FastAPI, SQLAlchemy and Alembic own storage and versioned records. SQLite is the local default. PostgreSQL supports independently running API and worker processes.
- LangGraph checkpoints and database leases preserve progress through restarts. Model usage, verification failures and search outcomes appear in the stored timeline. A secured SSE endpoint supports reconnecting clients.
- Discovery uses OpenAlex and Crossref DOI resolution. Uploaded PDFs retain page numbers and source offsets. Missing full text is labeled. Retrieval uses BM25, cached NVIDIA embeddings, exact dense matching, reciprocal-rank fusion and optional hosted reranking.
- Challenge reruns the selected hypothesis's counter-search. Successful challenges create a linked successor. Incomplete searches preserve the existing revision. Constraints and corpus changes invalidate applicable approvals.
- GitHub and Hugging Face results are read-only resource candidates. Passport exports explicitly leave unconfirmed versions, licenses and environment requirements unresolved.
- MCP is a trusted local stdio server. Use `MCP_PROJECT_ID=PROJECT_ID MCP_SCOPES=read,search uv run python -m backend.mcp_server`. The optional `run` scope allows queuing live investigations. HTTP API docs are available at `/docs`.

## Release checks

See the [latest QA report](docs/QA.md) for results, reproducible checks and remaining validation.

```sh
npm run build
uv run pytest -q
npx playwright install chromium
npm run test:e2e
uv run python -m evaluation.harness --dataset evaluation/synthetic.json --k 2
```

Browser tests use a disposable database and never call the model provider. The evaluation fixture checks the scoring pipeline. See [the evaluation protocol](docs/EVALUATION.md) for the requirements of a human-reviewed benchmark.

| Milestone | Verification |
| --- | --- |
| 1. Foundation | Build the frontend, create a project, persist constraints, and check queue recovery and authentication. |
| 2. Corpus | Search public metadata, resolve a DOI, and test PDF indexing, deduplication, and malformed file rejection. |
| 3. Evidence | Check lexical and hybrid ranking on the fixture. Open a graph and verify that a quoted source and a support verdict are distinct checks. |
| 4. Investigations | Verify bounded replanning, counter-search revisions, resume and cancellation behavior, and scoped MCP access. |
| 5. Decisions | Verify independent reviewer inputs, stale approval rejection, passport generation, and PDF and JSON export. |
| 6. Release | Run desktop and mobile browser tests, the PostgreSQL migration and worker smoke check, and the offline evaluator. Before publishing, run Compose on the target host and collect a held-out human-reviewed corpus. |

Review the [human-annotated SciFact baseline and recommendations](docs/SCIFACT-BENCHMARK.md) for measured retrieval and verification limits. In the workspace, the evidence inspector can show a quote alone, highlight it in the full passage, and preview its location on an uploaded PDF when a unique match exists, including scanned pages when local OCR can locate the quote.

## Deployment

Docker Compose defines PostgreSQL, a FastAPI service that serves the compiled frontend, and a separate investigation worker. Set `DB_PASSWORD` to a URL-safe secret, `COOKIE_SECURE=true`, and `ALLOWED_ORIGIN` to your HTTPS origin. Put the loopback API behind a TLS reverse proxy. Back up both the database and uploaded file volume. In production, configure at least one persistent worker. Every account owns its projects and can create revocable project-scoped guest links. Only distribute links from the authenticated HTTPS deployment.

This build uses a database queue and shared volume. Larger-corpus vector indexing, object storage, visual embeddings for figures, and hosted tracing are separate deployment and scale work.

## Hosted pilot

[Workspace](https://researchpilot-agentic-web.vercel.app) · [API health](https://researchpilot-agentic-api.vercel.app/api/v1/system/health)

The frontend proxies /api to a separate FastAPI project. Each account has a private workspace and revocable guest review links. The production database stores PDF bytes in PostgreSQL. Each function restores files on demand into temporary storage and verifies the document hash.

To deploy your own pair, edit the API destination in deploy/web.json. Run the following with Python 3.12 and the Vercel CLI.

```sh
python deploy/stage.py
(cd tmp/deploy/api && vercel link)
(cd tmp/deploy/web && vercel link)
```

Attach PostgreSQL to the API project and supply DATABASE_URL_UNPOOLED or DATABASE_URL. Set CRON_SECRET, ALLOWED_ORIGIN (the exact HTTPS web origin without trailing slash), NVIDIA_API_KEY and optional provider settings in the API production environment. Keep secrets out of the web project. Use dedicated empty staging directories for the first deployment.

```sh
python deploy/stage.py
(cd tmp/deploy/api && vercel deploy --prod)
(cd tmp/deploy/web && vercel deploy --prod)
```

Repeat the last three commands to publish changes. Git pushes run CI separately. Hosted uploads are limited to 4 MB in the browser. Use local OCR for scanned articles. Keep the investigation open while it runs. A signed daily request at 05:17 UTC checks monitors and attempts one queued job. Each function has a 300-second limit. Use the continuous worker deployment for long runs. A successful health response does not test external model availability.
