import { expect, test } from '@playwright/test';

test('desktop research workspace connects example evidence and reports', async ({ page }) => {
  const errors: string[] = [];
  await page.setViewportSize({ width: 1440, height: 1000 });
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Research overview' })).toBeVisible();
  await expect(page.getByText('EXAMPLE WORKSPACE', { exact: true })).toHaveCount(0);
  const grid = page.locator('.bento-grid');
  await expect(grid).toHaveCSS('display', 'grid');
  await expect(grid.locator(':scope > .bento-panel')).toHaveCount(8);
  // Measure the final layout independently of staggered entry transforms.
  await page.addStyleTag({content: ".bento-grid, .bento-grid * { animation: none !important; transition: none !important; }"});
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
  const question = await grid.getByRole('region', { name: /adaptive retrieval/i }).boundingBox();
  const papers = await grid.getByRole('button', { name: /Papers in library/ }).boundingBox();
  const directions = await grid.getByRole('button', { name: /Research directions/ }).boundingBox();
  expect(question).not.toBeNull();
  expect(papers).not.toBeNull();
  expect(directions).not.toBeNull();
  expect(question!.width).toBeGreaterThan(papers!.width * 2);
  expect(papers!.y).toBeCloseTo(question!.y, 0);
  expect(directions!.y).toBeGreaterThan(question!.y);
  expect(directions!.y + directions!.height).toBeCloseTo(question!.y + question!.height, 0);
  const nav = page.getByRole('navigation', { name: 'Main navigation' });
  await nav.getByRole('link', { name: 'Knowledge Map' }).click();
  await expect(page.getByRole('img', { name: /Evidence graph with/ })).toBeVisible();
  await nav.getByRole('link', { name: 'Reports' }).click();
  await expect(page.getByRole('link', { name: 'PDF', exact: true })).toBeVisible();
  const pdf = await page.request.get(await page.getByRole('link', { name: 'PDF', exact: true }).getAttribute('href') ?? '');
  expect(pdf.headers()['content-type']).toContain('application/pdf');
  expect((await pdf.body()).subarray(0, 5).toString()).toBe('%PDF-');
  expect(errors).toEqual([]);
});

test('project creation and constraint revisions persist after reload', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'New project', exact: true }).click();
  const form = page.getByRole('dialog');
  await form.getByLabel('Project name').fill('Reproducible retrieval study');
  await form.getByLabel('Research question').fill('How does adaptive retrieval affect evidence coverage?');
  await form.getByRole('button', { name: 'Create project' }).click();
  await expect(form).toHaveCount(0);
  await page.getByRole('link', { name: 'Settings', exact: true }).click();
  const constraints = page.getByLabel('One constraint per line');
  await constraints.fill('Use public datasets only.');
  await page.getByRole('button', { name: 'Save constraints' }).click();
  await expect(page.getByText('Constraints saved.', { exact: true })).toBeVisible();
  await page.reload();
  await expect(constraints).toHaveValue('Use public datasets only.');
});

test('mobile layout keeps navigation accessible without horizontal overflow', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Research overview' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole('button', { name: 'Open navigation' }).click();
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: /Library/ }).click();
  await expect(page).toHaveURL(/\/library$/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test('researcher can inspect the evidence attached to an agent handoff', async ({ page }) => {
  const run = {
    id: 'browser-run', objective: 'Verify research handoff visibility', status: 'needs_review',
    stage: 'discovery', created: 1700000000, error: '',
    usage: { calls: 0, strong_calls: 0, tokens: 0 },
    budget: { max_calls: 60, max_strong_calls: 12, max_tokens: 200000, deadline_seconds: 1200 },
  };
  await page.route('**/api/v1/projects/example-project/snapshot', async route => {
    const response = await route.fetch();
    const snapshot = await response.json();
    await route.fulfill({ response, json: { ...snapshot, runs: [run] } });
  });
  await page.route('**/api/v1/runs/browser-run/timeline', route => route.fulfill({ json: [] }));
  await page.route('**/api/v1/runs/browser-run/handoffs', route => route.fulfill({ json: [{
    id: 'message-test', version: 1, sender: 'discovery', recipient: 'claim_verifier',
    previous_id: null, retrieval_round: 0, query_count: 0, constraints_revision_id: null,
    inputs: { evidence_ids: [], claim_ids: [], gap_ids: [], review_ids: [], report_id: null, experiment_id: null },
    outputs: { evidence_ids: ['example-evidence-0'], claim_ids: [], gap_ids: [], review_ids: [], report_id: null, experiment_id: null },
  }] }));
  await page.goto('/investigations');
  const trail = page.getByRole('region', { name: 'Agent handoffs' });
  await expect(trail).toBeVisible();
  await trail.locator('summary').filter({ hasText: 'discovery → claim verifier' }).click();
  await trail.getByRole('button', { name: 'Open source passage example-evidence-0' }).click();
  await expect(page.getByRole('dialog')).toContainText('Passage shared by the agent');
  await expect(page.getByRole('dialog').locator('blockquote')).not.toBeEmpty();
});

test('review comparison distinguishes added, retired and retained objections', async ({ page }) => {
  const base = { created: 1700000000, kind: 'gap', body: { title: 'Fixed-budget hypothesis', counter_evidence: [] } };
  await page.route('**/api/v1/projects/example-project/snapshot', async route => {
    const response = await route.fetch();
    const snapshot = await response.json();
    const review = (id: string, gap: string, objections: string[]) => ({
      id, kind: 'review', created: 1700000000,
      body: { role: 'methodology', input_gap_ids: [gap], objections },
    });
    await route.fulfill({ response, json: { ...snapshot,
      gaps: [{ ...base, id: 'old-gap', superseded: true }, { ...base, id: 'new-gap', supersedes: 'old-gap' }],
      reviews: [
        review('old-review', 'old-gap', ['Check baseline fairness.', 'Document the budget.']),
        review('new-review', 'new-gap', ['Check baseline fairness.', 'Test isolated variance.']),
      ],
    } });
  });
  await page.goto('/gaps');
  await page.getByText('Compare challenge revisions', { exact: true }).click();
  const comparisons = page.locator('.reviewer-differences');
  await expect(comparisons).toContainText('No longer listed (1)');
  await expect(comparisons).toContainText('Test isolated variance.');
  await expect(comparisons).not.toContainText('Check baseline fairness.');
  await comparisons.getByLabel('Show retained objections').check();
  await expect(comparisons).toContainText('Check baseline fairness.');
});

test('claim quote matches the stored passage and supports a quote-only view', async ({ page }) => {
  await page.route('**/api/v1/projects/example-project/snapshot', async route => {
    const response = await route.fetch();
    const snapshot = await response.json();
    const [first, ...rest] = snapshot.claims;
    await route.fulfill({ response, json: { ...snapshot, claims: [
      { ...first, body: { ...first.body, demo: false, quote: 'combines a retriever with a sequence-to-sequence model' } }, ...rest,
    ] } });
  });
  await page.goto('/evidence');
  await page.locator('.claim-row').first().click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.locator('mark')).toHaveText('combines a retriever with a sequence-to-sequence model');
  await dialog.getByRole('button', { name: 'Quote only' }).click();
  await expect(dialog.locator('blockquote')).toHaveText('combines a retriever with a sequence-to-sequence model');
});
