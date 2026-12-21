# ResearchPilot verification · 19 December 2026

## Results

| Check | Result | Scope |
| --- | --- | --- |
| Production build | Passed | TypeScript and Vite |
| Python suite | 76 passed | Includes 100 controlled lease interruptions, verification, approval gates, actual local OCR, table extraction, scoped MCP tools and API tests |
| HTTP operation audit | 49 of 49 | Each documented API method and path had at least one successful FastAPI TestClient response. CI now enforces this. This measures route coverage only. |
| Browser suite | 11 passed | Chrome, all 22 navigation destinations, mobile and desktop, search, evidence, revisions, themes, simulation and a two-browser invitation, review, resolution and revocation |
| PostgreSQL | Passed | Disposable cluster, Alembic upgrade, HTTP submission, real worker code and LangGraph checkpoint replay, approval, execution and ZIP integrity. Uses a deterministic model adapter. |
| PDF regression | 21 of 21 unchanged | Existing frozen outputs matched. Eleven produced geometry, ten withheld it. Independent correctness scoring is pending. |
| Live connectors | Responded | OpenAlex search and recent-publication scan, Crossref DOI lookup, GitHub and Hugging Face, NVIDIA passage and query embeddings, cached hybrid ranking and two-candidate reranking |

## Live agent checks

Disposable projects used public LitSearch and SciFact excerpts. Reader, contradiction comparison, technical and statistical reviewers, meta-reviewer, manuscript, impact and novelty jobs reached human review. A result awaiting review can contain uncited or withheld sections. For example, the statistical reviewer returned no located evidence in this run. All eight review roles were exercised separately with test responses.

The broad manuscript request on table-heavy excerpts produced no approved statements. A focused SciFact abstract request initially failed because quoted text differed at line wraps and ligatures. After the matching fix, the focused rerun produced one independently audited statement linked to one source. Its preview returned 18 rectangles. No independent human rating is implied. The reader fell back to text and captions with zero images. Image interpretation remains unverified.

## Fixes covered by regression tests

- Prevent ambiguous capitalization variants from drawing multiple highlights. Handle line-break hyphens and common PDF ligatures by restoring the original span for audit. Preserve native reading order for detected sequential two-column prose on new uploads. Existing uploads retain their stored offsets.
- Record reasons for withheld manuscript suggestions. Keep unverified statements out of the insertable draft.
- Use the active database session for scheduled scans. Check interval throttling and pausing.
- Hide stale room contents after a failed invitation refresh. Exclude already submitted and ineligible assignments. Protect internal member and query-vector records in the MCP artifact reader.

## Repeat locally

Run from the repository root after installing project dependencies. The PostgreSQL smoke script needs local PostgreSQL binaries and a non-root account. Tesseract enables the live scan test.

```sh
npm run build
uv run pytest -q --check-api-routes
npm run test:e2e
sh tests/postgres_smoke.sh
```

The automated suites use disposable data and controlled provider responses. Live connector calls are separate checks and can consume provider budget. Five PyMuPDF binding deprecation warnings appeared in pytest. Docker Compose, production load and externally hosted HTTPS were outside this run. See [the release criteria](STUDIO.md) for the pending human assessment requirements.

## Query-specific paper navigation

The subsequent build passed 79 Python tests with the HTTP route check and 12 Playwright tests. The real PDF navigation test asks two questions of a SciFact excerpt, checks the correct passages and page, and exercises animated line overlays and replay. Additional checks cover focused document search, results beyond the first 300 characters, exact source offsets, OCR and invalid ranges.

Find literature searches the project and OpenAlex. Search inside papers in Research Library can target a single paper. Search highlights indicate text matches, not a verified answer. A semantic neighbor without matching words has no exact highlight. Online metadata and abstracts cannot establish PDF page numbers. A PDF with multiple indistinguishable occurrences may show the page without a highlighted region.

The NVIDIA vision model is independently configurable with MODEL_VISION. A live page request to Nemotron 3.5 Super VL returned HTTP 503. The application recorded the failure and labeled the text-only result. Successful multimodal dispatch was tested with a simulated response. The hosted image interpretation feature still needs live validation.
